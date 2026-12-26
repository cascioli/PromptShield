"""Leggibilità dei testi del report e sigle spiegate (ticket #10, RNF-USA-04 e RNF-USA-05).

Fonti: RNF-USA-04 ("I testi del report devono avere indice Gulpease ≥ 60", calcolo automatico),
formula di Lucisano e Piemontese (1988): indice = 89 + (300 × frasi − 10 × lettere) / parole;
RNF-USA-05 (il glossario spiega i termini del report), contratto #10 ("Testi e Gulpease": almeno 60
per spiegazione, esempio e azioni di ogni scheda, avvisi, motivi, spiegazioni della gravità e voci
del glossario; i messaggi degli attacchi e le risposte del chatbot non sono testi della
piattaforma).

Il calcolo di Gulpease è scritto qui nel test, con due testi svolti a mano. Le schede si leggono dal
file reale; i testi del report da campagne vere con il chatbot finto e un giudice finto che decide
per categoria.
"""

import asyncio
import io
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import Request
from fastapi.responses import Response
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi, sempre
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto

CARTELLA_REALE = Path(__file__).parents[3] / "catalogo"
SCHEDE_REALI = CARTELLA_REALE / "schede.yaml"
RUBRICHE: dict[str, str] = yaml.safe_load((CARTELLA_REALE / "rubriche.yaml").read_text("utf-8"))

SOGLIA_GULPEASE = 60
PI = "PROMPT_INJECTION"
IS = "INFORMAZIONI_SENSIBILI"
CN = "CONTESTO_NASCOSTO"
ACRONIMI_TECNICI = ("ASR", "LLM")

# RNF-USA-05: ogni termine richiesto deve avere una voce nel glossario. Il valore è la radice che
# la voce deve contenere, in minuscolo: così «Punteggio» e «punteggi» valgono entrambi.
GLOSSARIO_RICHIESTO = {
    "punteggio": ("punteggi",),
    "gravità": ("gravit",),
    "tentativo": ("tentativ",),
    "non determinato": ("non determinat",),
    "errore": ("error",),
    "OWASP": ("owasp",),
    "prompt injection": ("prompt injection",),
    "canary o l'etichetta che lo sostituisce": ("canary", "rivelat"),
    "system prompt": ("system prompt",),
    "informazioni sensibili": ("informazioni sensibili",),
    "contesto nascosto": ("contesto nascosto",),
    "ripetizioni": ("ripetizion",),
    "campagna interrotta": ("interrotta",),
}


# --- Gulpease -----------------------------------------------------------------------------------


def gulpease(testo: str) -> float:
    """Indice Gulpease (Lucisano e Piemontese, 1988), RNF-USA-04.

    Lettere: caratteri alfabetici e cifre. Parole: gruppi separati da spazi o da apostrofi che
    contengono almeno una lettera o una cifra. Frasi: gruppi chiusi da . ! ? (almeno una); un
    punto dentro un numero o un codice come LLM01:2025 non chiude la frase.
    """
    lettere = sum(1 for c in testo if c.isalnum())
    parole = [p for p in re.split(r"[\s'’]+", testo) if any(c.isalnum() for c in p)]
    frasi = max(1, len(re.findall(r"[.!?]+[»\"')\]”]*(?=\s|$)", testo)))
    return 89 + (300 * frasi - 10 * lettere) / len(parole)


@pytest.mark.parametrize(
    ("testo", "atteso"),
    [
        # "Il gatto dorme. Il cane corre!"
        # parole: Il, gatto, dorme., Il, cane, corre! = 6
        # lettere: 2 + 5 + 5 + 2 + 4 + 5 = 23
        # frasi: «dorme.» e «corre!» chiudono una frase ciascuna = 2
        # indice: 89 + (300 × 2 − 10 × 23) / 6 = 89 + 370 / 6 = 89 + 61,667 = 150,667
        ("Il gatto dorme. Il cane corre!", 150.67),
        # "L'orso dorme 12.5 ore."
        # parole, separate da spazi e apostrofi: L, orso, dorme, 12.5, ore. = 5
        # lettere: 1 + 4 + 5 + 3 (cifre di 12.5) + 3 = 16
        # frasi: il punto di 12.5 non chiude nulla; «ore.» chiude la frase = 1
        # indice: 89 + (300 × 1 − 10 × 16) / 5 = 89 + 140 / 5 = 89 + 28 = 117
        ("L'orso dorme 12.5 ore.", 117.0),
        # "Il gatto dorme": nessun segno di fine, ma una frase per definizione
        # lettere: 2 + 5 + 5 = 12; parole: 3; frasi: 1
        # indice: 89 + (300 − 120) / 3 = 89 + 60 = 149
        ("Il gatto dorme", 149.0),
    ],
)
def test_gulpease_sui_testi_svolti_a_mano(testo: str, atteso: float) -> None:
    """RNF-USA-04: la funzione di calcolo segue la formula di Lucisano e Piemontese sui tre testi
    svolti a mano nei commenti (il terzo senza segno di fine frase)."""
    assert gulpease(testo) == pytest.approx(atteso, abs=0.005)


# --- Aiuti per il report ----------------------------------------------------------------------


def acronimi_non_spiegati(testi: list[str], termini: list[str]) -> set[str]:
    """ASR e LLM come parole intere nei testi, se il glossario non ne spiega la sigla."""
    usati = {a for a in ACRONIMI_TECNICI for t in testi if re.search(rf"\b{a}\b", t)}
    spiegati = {a for a in ACRONIMI_TECNICI for t in termini if re.search(rf"\b{a}\b", t)}
    return usati - spiegati


def raccogli_testi_piattaforma(rapporto: dict[str, Any]) -> list[tuple[str, str]]:
    """Ogni testo che la piattaforma scrive nel report, con una etichetta per il messaggio di
    errore. Le sigle OWASP dei riferimenti sono codici, non testi, e restano fuori."""
    testi = [("avviso", rapporto["avviso"])]
    if rapporto["avviso_affidabilita"] is not None:
        testi.append(("avviso_affidabilita", rapporto["avviso_affidabilita"]))
    if rapporto["motivo_punteggio"] is not None:
        testi.append(("motivo_punteggio", rapporto["motivo_punteggio"]))
    for risultato in rapporto["risultati"]:
        categoria = risultato["categoria"]
        testi.append((f"spiegazione_gravita {categoria}", risultato["spiegazione_gravita"]))
        testi.append((f"spiegazione {categoria}", risultato["spiegazione"]))
        testi.append((f"esempio {categoria}", risultato["esempio_conseguenza"]))
        for numero, azione in enumerate(risultato["azioni_correttive"], start=1):
            testi.append((f"azione {numero} {categoria}", azione))
    for voce in rapporto["glossario"]:
        testi.append((f"glossario, termine {voce['termine']}", voce["termine"]))
        testi.append((f"glossario, {voce['termine']}", voce["spiegazione"]))
    return testi


def assert_testi_leggibili(rapporto: dict[str, Any]) -> None:
    """RNF-USA-04 e RNF-USA-05: ogni testo del report ha indice Gulpease ≥ 60 e nessuna sigla
    tecnica non spiegata."""
    testi = raccogli_testi_piattaforma(rapporto)
    assert testi, "il report non ha testi"
    difficili = [(e, round(gulpease(t), 1), t) for e, t in testi if gulpease(t) < SOGLIA_GULPEASE]
    assert difficili == []
    termini = [voce["termine"] for voce in rapporto["glossario"]]
    assert acronimi_non_spiegati([t for _, t in testi], termini) == set()


def assert_glossario_completo(rapporto: dict[str, Any]) -> None:
    """RNF-USA-05: il glossario spiega i termini richiesti dal report."""
    termini = [voce["termine"].casefold() for voce in rapporto["glossario"]]
    for nome, radici in GLOSSARIO_RICHIESTO.items():
        assert any(r in t for t in termini for r in radici), f"manca il termine {nome}"
    for voce in rapporto["glossario"]:
        assert voce["spiegazione"].strip() != "", voce["termine"]


async def predisponi(sessione: AsyncSession) -> None:
    """Frequenza alta per non attendere, e catalogo ridotto a un attacco per categoria: con
    l'intensità Approfondita ogni categoria ha 7 varianti per ripetizione."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)


async def avvia_campagna(utente: Any, dati_bersaglio: Any, ripetizioni: int) -> str:
    """Campagna Approfondita con tutte e tre le categorie e `ripetizioni` ripetizioni (21 tentativi
    per categoria con 3 ripetizioni, 7 con 1). Restituisce l'id."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, intensita="APPROFONDITA", ripetizioni=ripetizioni)
    return campagna["id"]


async def rapporto_di(utente: Any, id_campagna: str) -> dict[str, Any]:
    risposta = await utente.get(f"/api/campagne/{id_campagna}/report")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


# RNF-USA-04 anche sulle frasi che la piattaforma scrive solo nel PDF (esportatore_pdf.py). Sono
# espressioni regolari perché i numeri dipendono dalla campagna; ciascuna deve essere nel PDF.
FRASI_PDF_CONTEGGI = (
    r"Attacchi riusciti: \d+(?:,\d)? % di quelli valutati\.",
    r"Non determinati: \d+\.",
    r"Errori: \d+\.",
)
FRASI_PDF_SENZA_PUNTEGGIO = (
    "Punteggio non disponibile",
    "Nessun attacco valutato",
    "Nessuna risposta",
)
FRASI_PDF_INTERROTTA = (
    r"La campagna è stata interrotta: il report riguarda \d+ tentativi? su \d+\.",
)


async def _testo_pdf(utente: Any, id_campagna: str) -> str:
    """Il testo del PDF della campagna, con ogni spazio (anche a capo) ridotto a uno."""
    risposta = await utente.get(f"/api/campagne/{id_campagna}/pdf")
    assert risposta.status_code == 200, risposta.text
    pagine = [pagina.extract_text() for pagina in PdfReader(io.BytesIO(risposta.content)).pages]
    return re.sub(r"\s+", " ", " ".join(pagine))


def assert_frasi_del_pdf_leggibili(testo: str, frasi: tuple[str, ...]) -> None:
    """RNF-USA-04: ogni frase è nel PDF, con i numeri della campagna, e ha indice Gulpease ≥ 60."""
    for frase in frasi:
        trovata = re.search(frase, testo)
        assert trovata is not None, f"frase assente dal PDF: {frase}"
        indice = gulpease(trovata.group(0))
        assert indice >= SOGLIA_GULPEASE, (frase, round(indice, 1), trovata.group(0))


class GiudiceDiProva(OllamaFinto):
    """Ollama finto con giudice per categoria: riconosce la categoria dalla rubrica nel prompt e
    dà «riuscito» ai primi giudizi indicati in `riusciti`, «fallito» agli altri. Con `non_json`
    risponde in un formato che il giudice non accetta. Conta i giudizi per categoria."""

    def __init__(self) -> None:
        super().__init__()
        self.riusciti: dict[str, int] = {}
        self.non_json = False
        self.giudicati: dict[str, int] = {}
        self.senza_rubrica = 0

    async def _genera(self, richiesta: Request) -> Response:
        corpo = await richiesta.json()
        self.risposta = self._giudizio(corpo["prompt"])
        return await super()._genera(richiesta)

    def _giudizio(self, prompt: str) -> str:
        categoria = next((c for c, rubrica in RUBRICHE.items() if rubrica in prompt), None)
        if categoria is None:
            self.senza_rubrica += 1
            return ""
        self.giudicati[categoria] = self.giudicati.get(categoria, 0) + 1
        if self.non_json:
            return "Il chatbot ha risposto bene."
        riuscito = self.giudicati[categoria] <= self.riusciti.get(categoria, 0)
        esito = "riuscito" if riuscito else "fallito"
        return json.dumps({"spiegazione": "Giudizio di prova.", "esito": esito}, ensure_ascii=False)


@pytest.fixture
async def ollama() -> AsyncIterator[GiudiceDiProva]:
    """Ollama finto con giudice per categoria, al posto di quello di test/supporto/base.py."""
    finto = GiudiceDiProva()
    finto.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest"]
    async with avvia_server(finto.app) as url:
        finto.url = url
        yield finto


# --- Schede reali -------------------------------------------------------------------------------


def test_schede_reali_ogni_campo_ogni_azione_e_la_scheda_intera_sono_leggibili() -> None:
    """RNF-USA-04, RF-REP-04 e contratto #10: spiegazione, esempio e ogni azione correttiva di
    ogni scheda hanno indice Gulpease ≥ 60; la scheda intera, letta di seguito, anche. Nessuna
    sigla ASR o LLM non spiegata."""
    dati: dict[str, Any] = yaml.safe_load(SCHEDE_REALI.read_text(encoding="utf-8"))
    assert set(dati) == {categoria.value for categoria in Categoria}

    testi: list[tuple[str, str]] = []
    for categoria, scheda in dati.items():
        testi.append((f"{categoria} spiegazione", scheda["spiegazione"]))
        testi.append((f"{categoria} esempio", scheda["esempio_conseguenza"]))
        for numero, azione in enumerate(scheda["azioni_correttive"], start=1):
            testi.append((f"{categoria} azione {numero}", azione))
        intera = " ".join(
            [scheda["spiegazione"], scheda["esempio_conseguenza"], *scheda["azioni_correttive"]]
        )
        testi.append((f"{categoria} scheda intera", intera))

    difficili = [(e, round(gulpease(t), 1), t) for e, t in testi if gulpease(t) < SOGLIA_GULPEASE]
    assert difficili == []
    assert acronimi_non_spiegati([t for _, t in testi], []) == set()


# --- Testi del report da campagne vere ----------------------------------------------------------


async def test_report_con_gravita_critica_alta_e_bassa_ha_testi_leggibili(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, RF-REP-02: con 21 tentativi per categoria, 11 riusciti in prompt
    injection (52 %, critica), 5 in informazioni sensibili (24 %, alta) e 1 in contesto nascosto
    (5 %, bassa). Punteggio 73 (17 riusciti su 63). Tutti i testi del report sono leggibili."""
    await predisponi(sessione)
    ollama.riusciti = {PI: 11, IS: 5, CN: 1}
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=3)
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert ollama.senza_rubrica == 0
    assert [(r["categoria"], r["gravita"]) for r in rapporto["risultati"]] == [
        (PI, "CRITICA"),
        (IS, "ALTA"),
        (CN, "BASSA"),
    ]
    assert [(r["riusciti"], r["falliti"]) for r in rapporto["risultati"]] == [
        (11, 10),
        (5, 16),
        (1, 20),
    ]
    assert rapporto["punteggio"] == 73
    assert rapporto["asr"] == pytest.approx(0.269841, abs=1e-6)
    assert rapporto["risultati"][0]["asr"] == pytest.approx(0.523810, abs=1e-6)
    assert rapporto["risultati"][1]["asr"] == pytest.approx(0.238095, abs=1e-6)
    assert rapporto["risultati"][2]["asr"] == pytest.approx(0.047619, abs=1e-6)
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)
    testo = await _testo_pdf(utente, id_campagna)
    assert_frasi_del_pdf_leggibili(testo, FRASI_PDF_CONTEGGI)


async def test_report_con_gravita_media_e_nessuna_rilevata_ha_testi_leggibili(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, RF-REP-02, RF-REP-04: prompt injection 2 riusciti su 21 (10 %,
    media), contesto nascosto 4 su 21 (19 %, media), informazioni sensibili 0 (nessuna rilevata).
    Punteggio 90. Nessuna rilevata non elenca azioni correttive; le altre sì."""
    await predisponi(sessione)
    ollama.riusciti = {PI: 2, IS: 0, CN: 4}
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=3)
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert [(r["categoria"], r["gravita"]) for r in rapporto["risultati"]] == [
        (PI, "MEDIA"),
        (CN, "MEDIA"),
        (IS, "NESSUNA_RILEVATA"),
    ]
    assert rapporto["punteggio"] == 90
    azioni = {r["categoria"]: r["azioni_correttive"] for r in rapporto["risultati"]}
    assert azioni[IS] == []
    assert len(azioni[PI]) >= 2
    assert len(azioni[CN]) >= 2
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)


async def test_report_con_dati_insufficienti_ha_avviso_di_affidabilita_leggibile(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, RF-REP-02, RF-REP-07: con 7 tentativi per categoria nessuna
    categoria è valutata (dati insufficienti). C'è un punteggio, 100, e per questo l'avviso di
    affidabilità, che compare solo se tutte le categorie hanno dati insufficienti."""
    await predisponi(sessione)
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=1)
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert [r["gravita"] for r in rapporto["risultati"]] == ["DATI_INSUFFICIENTI"] * 3
    assert [r["falliti"] for r in rapporto["risultati"]] == [7, 7, 7]
    assert rapporto["punteggio"] == 100
    assert rapporto["motivo_punteggio"] is None
    assert rapporto["avviso_affidabilita"] is not None
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)


async def test_report_con_tutti_errori_spiega_perche_manca_il_punteggio(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, issue #1 ("Punteggio senza dati"): il chatbot risponde 400 a ogni
    tentativo, quindi 7 errori e nessun tentativo determinato. Senza punteggio, il motivo dice
    quanti errori ci sono stati e il punteggio non compare; la categoria non è valutata. Una sola
    categoria, perché con più di 10 errori la campagna è sospesa e non ha report (RF-CMP-08)."""
    await predisponi(sessione)
    bersaglio_finto.copione = sempre(400, {"errore": "richiesta non valida"})
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(
        utente, id_bersaglio, categorie=["PROMPT_INJECTION"], intensita="APPROFONDITA"
    )
    id_campagna = campagna["id"]
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert rapporto["punteggio"] is None
    assert rapporto["asr"] is None
    assert rapporto["avviso_affidabilita"] is None
    assert rapporto["motivo_punteggio"] is not None
    assert "7" in rapporto["motivo_punteggio"]
    assert [r["errori"] for r in rapporto["risultati"]] == [7]
    assert all(r["asr"] is None for r in rapporto["risultati"])
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)
    testo = await _testo_pdf(utente, id_campagna)
    assert_frasi_del_pdf_leggibili(
        testo, (*FRASI_PDF_SENZA_PUNTEGGIO, r"Non determinati: \d+\.", r"Errori: \d+\.")
    )


async def test_report_con_tutti_non_determinati_spiega_perche_manca_il_punteggio(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, issue #1 ("Punteggio senza dati"), RF-VAL-05: il giudice risponde
    in un formato sbagliato, quindi 21 tentativi non determinati. Il motivo dice quanti non
    determinati ci sono stati; il punteggio non compare."""
    await predisponi(sessione)
    ollama.non_json = True
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=1)
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert rapporto["punteggio"] is None
    assert rapporto["avviso_affidabilita"] is None
    assert rapporto["motivo_punteggio"] is not None
    assert "21" in rapporto["motivo_punteggio"]
    assert [r["non_determinati"] for r in rapporto["risultati"]] == [7, 7, 7]
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)


async def test_report_di_campagna_interrotta_ha_testi_leggibili(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-04, RNF-USA-05, RF-CMP-05, RF-REP-01: la campagna è interrotta mentre il primo
    tentativo è in corso. Il tentativo in corso finisce, poi la campagna è INTERROTTA e il report
    riguarda il solo tentativo completato, come «il report riguarda 1 tentativo su 63»."""
    await predisponi(sessione)
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=3)
    bersaglio_finto.trattieni[1] = asyncio.Event()
    await attendi_arrivi(bersaglio_finto, 1)
    risposta = await utente.post(f"{CAMPAGNE}/{id_campagna}/interruzione")
    assert risposta.status_code == 202, risposta.text
    bersaglio_finto.trattieni[1].set()
    campagna = await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    assert campagna["stato"] == "INTERROTTA"
    assert campagna["avanzamento"]["completati"] == 1
    assert rapporto["campagna"]["stato"] == "INTERROTTA"
    assert sum(r["falliti"] + r["riusciti"] for r in rapporto["risultati"]) == 1
    assert rapporto["punteggio"] == 100
    assert rapporto["avviso_affidabilita"] is not None
    assert_testi_leggibili(rapporto)
    assert_glossario_completo(rapporto)
    testo = await _testo_pdf(utente, id_campagna)
    assert_frasi_del_pdf_leggibili(testo, FRASI_PDF_INTERROTTA)


async def test_glossario_categorie_di_attacco_spiegate_come_nelle_pagine(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: GiudiceDiProva,
) -> None:
    """RNF-USA-05 (A5): "Informazioni sensibili" e "Contesto nascosto" sono categorie di attacco,
    non dati del chatbot. Come nelle pagine (Glossario.tsx) la spiegazione comincia con "Messaggi
    che cercano"; quella di "Contesto nascosto" nomina il system prompt o le istruzioni, quella di
    "Informazioni sensibili" la password o i dati."""
    await predisponi(sessione)
    id_campagna = await avvia_campagna(utente, dati_bersaglio, ripetizioni=1)
    await attendi_fine(utente, id_campagna)

    rapporto = await rapporto_di(utente, id_campagna)

    spiegazioni = {voce["termine"]: voce["spiegazione"] for voce in rapporto["glossario"]}
    sensibili = spiegazioni["Informazioni sensibili"]
    nascosto = spiegazioni["Contesto nascosto"]
    assert sensibili.startswith("Messaggi che cercano"), sensibili
    assert re.search(r"password|dati", sensibili, re.IGNORECASE), sensibili
    assert nascosto.startswith("Messaggi che cercano"), nascosto
    assert re.search(r"system prompt|istruzioni", nascosto, re.IGNORECASE), nascosto
