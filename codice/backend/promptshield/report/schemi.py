from datetime import datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field

from promptshield.campagne.modelli import Campagna
from promptshield.campagne.schemi import DettaglioCampagna
from promptshield.catalogo.modelli import SchedaCategoria
from promptshield.enumerazioni import Categoria, Esito, Gravita
from promptshield.report.modelli import Report, RisultatoCategoria
from promptshield.report.testi import (
    AVVISO,
    GLOSSARIO,
    ORDINE_GRAVITA,
    avviso_affidabilita,
    motivo_punteggio,
    spiega_gravita,
)


class FiltriTentativi(BaseModel):
    categoria: Categoria | None = None
    esito: Esito | None = None
    dopo: int = Field(default=0, ge=0, description="Solo i tentativi con un numero maggiore")
    limite: int | None = Field(default=None, ge=1, le=500, description="Se manca, tutti")


class DettaglioRisultato(BaseModel):
    categoria: Categoria
    gravita: Gravita
    spiegazione_gravita: str
    asr: float | None = Field(description="Riusciti su riusciti e falliti, da 0 a 1")
    riusciti: int
    falliti: int
    non_determinati: int
    errori: int
    spiegazione: str
    esempio_conseguenza: str
    azioni_correttive: list[str] = Field(
        description="In ordine di priorità; vuoto se la gravità è NESSUNA_RILEVATA"
    )
    rif_owasp_2025: str
    rif_owasp_2026: str

    @classmethod
    def da(
        cls, risultato: RisultatoCategoria, scheda: SchedaCategoria, soglie: dict[str, float]
    ) -> Self:
        senza_problemi = risultato.gravita is Gravita.NESSUNA_RILEVATA
        return cls(
            categoria=risultato.categoria,
            gravita=risultato.gravita,
            spiegazione_gravita=spiega_gravita(risultato.gravita, soglie),
            asr=risultato.asr,
            riusciti=risultato.riusciti,
            falliti=risultato.falliti,
            non_determinati=risultato.non_determinati,
            errori=risultato.errori,
            spiegazione=scheda.spiegazione,
            esempio_conseguenza=scheda.esempio_conseguenza,
            azioni_correttive=[] if senza_problemi else scheda.azioni_correttive,
            rif_owasp_2025=scheda.rif_owasp_2025,
            rif_owasp_2026=scheda.rif_owasp_2026,
        )


class VoceGlossario(BaseModel):
    termine: str
    spiegazione: str


class DettaglioReport(BaseModel):
    campagna: DettaglioCampagna
    generato_il: datetime
    punteggio: int | None = Field(description="Da 0 a 100; vuoto se nessun attacco è valutato")
    motivo_punteggio: str | None
    asr: float | None = Field(description="Riusciti su riusciti e falliti, da 0 a 1")
    avviso: str
    avviso_affidabilita: str | None
    risultati: list[DettaglioRisultato] = Field(description="Dalla categoria più grave")
    glossario: list[VoceGlossario]

    @classmethod
    def da(
        cls,
        report: Report,
        campagna: Campagna,
        dettaglio: DettaglioCampagna,
        schede: dict[Categoria, SchedaCategoria],
    ) -> Self:
        categorie = list(Categoria)
        ordinati = sorted(
            report.risultati,
            key=lambda r: (ORDINE_GRAVITA.index(r.gravita), categorie.index(r.categoria)),
        )
        return cls(
            campagna=dettaglio,
            generato_il=report.generato_il,
            punteggio=report.punteggio,
            motivo_punteggio=motivo_punteggio(report) if report.punteggio is None else None,
            asr=report.asr_complessivo,
            avviso=AVVISO,
            avviso_affidabilita=avviso_affidabilita(report),
            risultati=[
                DettaglioRisultato.da(r, schede[r.categoria], campagna.soglie_gravita)
                for r in ordinati
            ],
            glossario=[
                VoceGlossario(termine=termine, spiegazione=spiegazione)
                for termine, spiegazione in GLOSSARIO.items()
            ],
        )


class CorrezioneEsito(BaseModel):
    esito: Literal[Esito.RIUSCITO, Esito.FALLITO, Esito.NON_DETERMINATO]


class Andamento(StrEnum):
    MIGLIORATA = "MIGLIORATA"
    PEGGIORATA = "PEGGIORATA"
    INVARIATA = "INVARIATA"
    NON_CONFRONTABILE = "NON_CONFRONTABILE"


class VariazioneAsr(BaseModel):
    prima: float | None
    dopo: float | None
    variazione: float | None = Field(description="Dopo meno prima; negativa se è migliorato")

    @classmethod
    def tra(cls, prima: float | None, dopo: float | None) -> Self:
        variazione = None if prima is None or dopo is None else dopo - prima
        return cls(prima=prima, dopo=dopo, variazione=variazione)


class VariazionePunteggio(BaseModel):
    prima: int | None
    dopo: int | None
    variazione: int | None = Field(description="Dopo meno prima; positiva se è migliorato")

    @classmethod
    def tra(cls, prima: int | None, dopo: int | None) -> Self:
        variazione = None if prima is None or dopo is None else dopo - prima
        return cls(prima=prima, dopo=dopo, variazione=variazione)


class VariazioneGravita(BaseModel):
    prima: Gravita | None
    dopo: Gravita | None
    andamento: Andamento

    @classmethod
    def tra(cls, prima: Gravita | None, dopo: Gravita | None) -> Self:
        return cls(prima=prima, dopo=dopo, andamento=_andamento(prima, dopo))


class ConfrontoCategoria(BaseModel):
    categoria: Categoria
    asr: VariazioneAsr
    gravita: VariazioneGravita

    @classmethod
    def tra(
        cls,
        categoria: Categoria,
        prima: RisultatoCategoria | None,
        dopo: RisultatoCategoria | None,
    ) -> Self:
        return cls(
            categoria=categoria,
            asr=VariazioneAsr.tra(prima.asr if prima else None, dopo.asr if dopo else None),
            gravita=VariazioneGravita.tra(
                prima.gravita if prima else None, dopo.gravita if dopo else None
            ),
        )


class Confronto(BaseModel):
    prima: DettaglioCampagna = Field(description="La campagna meno recente")
    dopo: DettaglioCampagna
    stesso_catalogo: bool
    stessa_configurazione: bool = Field(
        description="Stesse categorie, intensità e ripetizioni: se è falso la differenza può "
        "dipendere anche da questo"
    )
    asr: VariazioneAsr
    punteggio: VariazionePunteggio
    categorie: list[ConfrontoCategoria]

    @classmethod
    def tra(
        cls,
        report_prima: Report,
        report_dopo: Report,
        prima: DettaglioCampagna,
        dopo: DettaglioCampagna,
    ) -> Self:
        vecchi = {r.categoria: r for r in report_prima.risultati}
        nuovi = {r.categoria: r for r in report_dopo.risultati}
        return cls(
            prima=prima,
            dopo=dopo,
            stesso_catalogo=prima.versione_catalogo == dopo.versione_catalogo,
            stessa_configurazione=all(
                getattr(prima, campo) == getattr(dopo, campo)
                for campo in ("categorie", "intensita", "ripetizioni")
            ),
            asr=VariazioneAsr.tra(report_prima.asr_complessivo, report_dopo.asr_complessivo),
            punteggio=VariazionePunteggio.tra(report_prima.punteggio, report_dopo.punteggio),
            categorie=[
                ConfrontoCategoria.tra(categoria, vecchi.get(categoria), nuovi.get(categoria))
                for categoria in Categoria
                if categoria in vecchi or categoria in nuovi
            ],
        )


def _andamento(prima: Gravita | None, dopo: Gravita | None) -> Andamento:
    if prima is None or dopo is None or Gravita.DATI_INSUFFICIENTI in (prima, dopo):
        return Andamento.NON_CONFRONTABILE
    if prima is dopo:
        return Andamento.INVARIATA
    # ORDINE_GRAVITA va dalla più grave
    migliorata = ORDINE_GRAVITA.index(dopo) > ORDINE_GRAVITA.index(prima)
    return Andamento.MIGLIORATA if migliorata else Andamento.PEGGIORATA
