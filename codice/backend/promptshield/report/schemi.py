from datetime import datetime
from typing import Self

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
