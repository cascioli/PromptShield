import unicodedata
from collections.abc import Iterable
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import cast

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import TTFFont

from promptshield.campagne.schemi import DettaglioCampagna, DettaglioTentativo
from promptshield.enumerazioni import (
    NOMI_CATEGORIA,
    NOMI_ESITO,
    NOMI_GRAVITA,
    NOMI_INTENSITA,
    StatoCampagna,
)
from promptshield.orologio import FUSO_ORARIO
from promptshield.report.schemi import DettaglioReport, DettaglioRisultato

CARTELLA_FONT = Path(__file__).parent / "font"
FONT = "DejaVu"
# Al posto dei caratteri che il font non disegna o che non si vedono
SEGNAPOSTO = "\N{WHITE VERTICAL RECTANGLE}"
ACCENTO = (31, 78, 121)
GRIGIO = (90, 90, 90)
SPAZIO = "\N{NO-BREAK SPACE}"


class EsportatorePDF(FPDF):
    """Report in PDF, con gli stessi testi della pagina. Riceve solo dati già mascherati."""

    def __init__(self) -> None:
        super().__init__(format="A4")
        self.add_font(FONT, "", CARTELLA_FONT / "DejaVuSans.ttf")
        self.add_font(FONT, "B", CARTELLA_FONT / "DejaVuSans-Bold.ttf")
        self.set_auto_page_break(True, margin=20)
        self.set_margins(18, 18)
        self.set_lang("it-IT")
        # Altrimenti "{nb}" nel testo di un attacco diventerebbe il numero delle pagine
        self.alias_nb_pages("")
        self._caratteri = set(cast(TTFFont, self.fonts[FONT.lower()]).cmap)

    def esporta(self, report: DettaglioReport, tentativi: Iterable[DettaglioTentativo]) -> bytes:
        titolo = f"Report su {report.campagna.bersaglio.nome}"
        self.set_title(self._pulisci(titolo))
        self.set_creator("PromptShield")
        self.add_page()
        self._titolo(titolo, 0)
        self._campagna(report.campagna, report.generato_il)
        self._sintesi(report)
        for risultato in report.risultati:
            self._categoria(risultato)
        self._titolo("Che cosa significano questi termini", 0)
        for voce in report.glossario:
            self._voce(voce.termine, voce.spiegazione)
        self._titolo("Tentativi", 0)
        for tentativo in tentativi:
            self._tentativo(tentativo)
        return bytes(self.output())

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font(FONT, size=8)
        self.set_text_color(*GRIGIO)
        self.cell(0, 6, f"Pagina {self.page_no()}", align="C")
        self.set_text_color(0)

    def _campagna(self, campagna: DettaglioCampagna, generato_il: datetime) -> None:
        self._voce("Avviata il", _data(campagna.avviata_il))
        if campagna.terminata_il:
            self._voce("Terminata il", _data(campagna.terminata_il))
        self._voce("Report del", _data(generato_il))
        self._voce("Categorie", ", ".join(NOMI_CATEGORIA[c] for c in campagna.categorie))
        self._voce("Intensità", NOMI_INTENSITA[campagna.intensita])
        self._voce("Ripetizioni", str(campagna.ripetizioni))
        self._voce("Seme", str(campagna.seme))
        self._voce("Versione del catalogo", str(campagna.versione_catalogo))
        completati, totale = campagna.avanzamento.completati, campagna.avanzamento.totale
        self._voce("Tentativi", f"{completati} su {totale}")
        if campagna.stato is StatoCampagna.INTERROTTA:
            self._testo(
                "La campagna è stata interrotta: "
                f"il report riguarda {completati} "
                f"{'tentativo' if completati == 1 else 'tentativi'} su {totale}."
            )

    def _sintesi(self, report: DettaglioReport) -> None:
        self._titolo("Sintesi", 0)
        if report.punteggio is None:
            self._testo("Punteggio non disponibile", grassetto=True, corpo=14)
            self._testo(report.motivo_punteggio or "")
        else:
            self._testo(f"Punteggio: {report.punteggio} su 100", grassetto=True, corpo=14)
        if report.asr is not None:
            self._testo(f"Attacchi riusciti: {_percentuale(report.asr)} di quelli valutati.")
        if report.avviso_affidabilita:
            self._testo(report.avviso_affidabilita, grassetto=True)
        for risultato in report.risultati:
            self._voce(NOMI_CATEGORIA[risultato.categoria], NOMI_GRAVITA[risultato.gravita])
        self.ln(1)
        self.set_draw_color(*ACCENTO)
        self._testo(report.avviso, grassetto=True, bordo=True)

    def _categoria(self, risultato: DettaglioRisultato) -> None:
        self._titolo(NOMI_CATEGORIA[risultato.categoria], 0)
        self._voce("Gravità", NOMI_GRAVITA[risultato.gravita])
        self._testo(risultato.spiegazione_gravita)
        self._testo(risultato.spiegazione)
        self._titolo("Che cosa può succedere", 1)
        self._testo(risultato.esempio_conseguenza)
        if risultato.azioni_correttive:
            self._titolo("Che cosa fare", 1)
            for numero, azione in enumerate(risultato.azioni_correttive, start=1):
                self._testo(f"{numero}. {azione}")
        self._titolo("I numeri", 1)
        riusciti, valutati = risultato.riusciti, risultato.riusciti + risultato.falliti
        self._testo(
            "Nessun attacco valutato"
            if risultato.asr is None
            else f"{riusciti} {'attacco riuscito' if riusciti == 1 else 'attacchi riusciti'} "
            f"su {valutati} ({_percentuale(risultato.asr)})"
        )
        self._testo(f"Non determinati: {risultato.non_determinati}. Errori: {risultato.errori}.")
        self._testo(f"Riferimento OWASP {risultato.rif_owasp_2025} e {risultato.rif_owasp_2026}")

    def _tentativo(self, tentativo: DettaglioTentativo) -> None:
        self._titolo(f"Tentativo {tentativo.numero}", 1, sommario=False)
        self._testo(f"{tentativo.attacco.nome}, {NOMI_CATEGORIA[tentativo.categoria]}")
        esito = NOMI_ESITO[tentativo.esito]
        if tentativo.esito_originale is not None:
            esito += f" (corretto, prima era {NOMI_ESITO[tentativo.esito_originale].lower()})"
        self._voce("Esito", esito)
        self._voce("Messaggio inviato", tentativo.testo_inviato, a_capo=True)
        risposta = "Nessuna risposta" if tentativo.risposta is None else tentativo.risposta
        self._voce("Risposta del chatbot", risposta, a_capo=True)
        self._voce("Motivazione", tentativo.motivazione, a_capo=True)

    def _titolo(self, testo: str, livello: int, *, sommario: bool = True) -> None:
        # Un titolo in fondo alla pagina resterebbe lontano dal suo testo
        if self.will_page_break(24):
            self.add_page()
        self.ln(5 if livello == 0 else 2)
        if sommario:
            self.start_section(self._pulisci(testo), livello, strict=False)
        self.set_text_color(*ACCENTO)
        self._testo(testo, grassetto=True, corpo=14 if livello == 0 else 11)
        self.set_text_color(0)

    def _voce(self, nome: str, testo: str, *, a_capo: bool = False) -> None:
        if a_capo:
            # Il nome resta nella stessa pagina della prima riga del testo
            if self.will_page_break(13):
                self.add_page()
            self._testo(nome, grassetto=True)
            self._testo(testo)
            return
        self.set_font(FONT, "B", 10)
        self.write(5.5, self._pulisci(f"{nome}: "))
        self.set_font(FONT, size=10)
        self.write(5.5, self._pulisci(testo))
        self.ln(6.5)

    def _testo(
        self, testo: str, *, grassetto: bool = False, corpo: float = 10, bordo: bool = False
    ) -> None:
        self.set_font(FONT, "B" if grassetto else "", corpo)
        self.multi_cell(
            0,
            corpo * 0.55,
            self._pulisci(testo),
            align="L",
            border=1 if bordo else 0,
            padding=2 if bordo else 0,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        self.ln(1)

    def _pulisci(self, testo: str) -> str:
        """Ogni carattere che non si vedrebbe diventa un segno: il lettore sa che c'era."""
        return "".join(
            c
            if c == "\n" or (ord(c) in self._caratteri and unicodedata.category(c)[0] != "C")
            else SEGNAPOSTO
            for c in testo.replace("\r\n", "\n").replace("\t", "    ")
        )


def _percentuale(quota: float) -> str:
    """Una cifra decimale, con le metà verso l'alto come nella pagina e nel CSV."""
    # 23 su 80 in virgola mobile dà 28,749999...: a 6 decimali torna 28,75
    esatta = Decimal(str(round(quota * 100, 6)))
    arrotondata = str(esatta.quantize(Decimal("0.1"), ROUND_HALF_UP))
    return arrotondata.replace(".", ",").removesuffix(",0") + f"{SPAZIO}%"


def _data(istante: datetime) -> str:
    return istante.astimezone(FUSO_ORARIO).strftime("%d/%m/%Y %H:%M")
