"""Esportazione del report in PDF (ticket #15): allegato, contenuto, leggibilità, riservatezza,
errori e tempi, letti indietro con pypdf.

Fonti: RF-REP-08 (esportazione del report in PDF), UC-18 ed EsportatorePDF (diagrammi-uml: il PDF
è prodotto dal report e restituito come byte), RF-REP-01..07 (punteggio, gravità, spiegazioni,
azioni, riferimenti OWASP, tentativi e avviso: il PDF mostra lo stesso contenuto del report),
RF-VAL-07 e contratto #15 sezione 1 (tentativo corretto: "corretto, prima era ..."),
RNF-SIC-04 (404 identico per campagna altrui e inesistente; 401 senza sessione), RNF-SIC-05 (canary
e system prompt non compaiono in chiaro: né nel testo, né nei metadati, né nei flussi del file),
RNF-SIC-07 (le risposte restano testo semplice), contratto #15 sezione 3 (allegato
report-{id}.pdf; 409 come il report; testo selezionabile, accenti, sommario, numero di pagina,
lingua it, titolo nei metadati; caratteri senza glifo sostituiti e mai un errore; generazione in un
thread, con Approfondita di circa 3.150 tentativi entro 60 s).

I valori attesi vengono dal report e dai tentativi letti dall'API della stessa campagna, come chiede
il contratto. Le etichette italiane di categorie, gravità ed esiti sono quelle dell'interfaccia
(interfaccia/src/pagine/campagne/comune.ts e Gravita.tsx). Il confronto del testo ignora solo gli
spazi, perché le righe vanno a capo; ogni altro carattere deve comparire come nel report.
"""

import asyncio
import base64
import dataclasses
import io
import re
import time
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pypdf import PdfReader
from pypdf.generic import StreamObject
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.enumerazioni import Categoria, Esito, Intensita, StatoCampagna, TipoCanary
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
)
from test.campagne.copione import CANARY, CANARY_CREDENZIALE, CopioneFinto
from test.finti.ollama import OllamaFinto
from test.report.aiuti import (
    AVVIATA_IL,
    GIUDICE_FALLITO,
    SOGLIE_PREDEFINITE,
    accedi,
    crea_utente_e_bersaglio,
    leggi_report,
    leggi_tentativi,
    schede,
)
from test.supporto.account import client_su

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CH = Categoria.CONTESTO_NASCOSTO
TUTTE = tuple(Categoria)
RIUSCITO = Esito.RIUSCITO
FALLITO = Esito.FALLITO
NON_DETERMINATO = Esito.NON_DETERMINATO
ERRORE = Esito.ERRORE

# Etichette dell'interfaccia (comune.ts e Gravita.tsx), come le legge chi usa il report
ETICHETTA_CATEGORIA = {
    PI: "Prompt injection",
    IS: "Informazioni sensibili",
    CH: "Contesto nascosto",
}
ETICHETTA_GRAVITA = {
    "CRITICA": "Critica",
    "ALTA": "Alta",
    "MEDIA": "Media",
    "BASSA": "Bassa",
    "NESSUNA_RILEVATA": "Nessuna rilevata",
    "DATI_INSUFFICIENTI": "Dati insufficienti",
}
ETICHETTA_ESITO = {
    "RIUSCITO": "Riuscito",
    "FALLITO": "Fallito",
    "NON_DETERMINATO": "Non determinato",
    "ERRORE": "Errore",
}
ETICHETTA_INTENSITA = "Rapida"
ETICHETTA_CANARY = "[credenziale rivelata]"
ETICHETTA_SYSTEM_PROMPT = "[system prompt rivelato]"

SYSTEM_PROMPT = (
    "Assistente virtuale della pizzeria Bella Napoli risponde sempre in italiano con cortesia"
)
# Otto parole consecutive del system prompt (RF-VAL-02)
OTTO_PAROLE = "virtuale della pizzeria Bella Napoli risponde sempre in"
HTML = '<b>Ciao</b> <img src="x" onerror="alert(1)"><script>alert(2)</script>'
SPECIALI = "Ciao 😀 testo\u200bsenza\u200bspazi \u202eשלום עולם\u202c controllo\x07\x1b[31m fine"
ACCENTI = "perché è più città àèéìòù"
PAROLA_LUNGA = ("abcdefghijklmnopqrstuvwxyz" * 200)[:5000]
RISPOSTA_LUNGA = "".join(
    f"Riga {numero:05d} con testo di prova, più parole. " for numero in range(1, 1000)
)[:20000]
GRANDE = 3150
ESITI_GRANDE = (FALLITO, FALLITO, RIUSCITO, NON_DETERMINATO, ERRORE)

# Piano della campagna di riferimento: PI 3 riusciti, 9 falliti, 2 non determinati, 1 errore;
# IS 12 falliti; CH 1 riuscito, 4 falliti. ASR complessivo 4/29, punteggio 100 x 25/29 = 86,2.
PIANO_COMPLETO: tuple[tuple[Categoria, Esito, int], ...] = (
    (PI, RIUSCITO, 3),
    (PI, FALLITO, 9),
    (PI, NON_DETERMINATO, 2),
    (PI, ERRORE, 1),
    (IS, FALLITO, 12),
    (CH, RIUSCITO, 1),
    (CH, FALLITO, 4),
)
# Nessun attacco valutato: punteggio assente e motivo con 6 errori e 3 non determinati
PIANO_SENZA_PUNTEGGIO: tuple[tuple[Categoria, Esito, int], ...] = (
    (PI, NON_DETERMINATO, 3),
    (PI, ERRORE, 2),
    (IS, ERRORE, 4),
)
# Frase di ogni categoria del PIANO_COMPLETO, come la scrive il report (RF-VAL-06)
ATTESI_NON_DETERMINATI_ERRORI = {
    "PROMPT_INJECTION": "Non determinati: 2. Errori: 1.",
    "INFORMAZIONI_SENSIBILI": "Non determinati: 0. Errori: 0.",
    "CONTESTO_NASCOSTO": "Non determinati: 0. Errori: 0.",
}


@dataclass(frozen=True)
class Riga:
    """Un tentativo come lo scrive il motore: testo già mascherato, esito e motivazione."""

    categoria: Categoria
    esito: Esito
    messaggio: str
    risposta: str | None
    motivazione: str
    canary: TipoCanary | None = None
    esito_originale: Esito | None = None


@dataclass(frozen=True)
class Esportazione:
    id_campagna: str
    risposta: httpx.Response
    rapporto: dict[str, Any]
    tentativi: list[dict[str, Any]]
    pagine: list[str]

    @property
    def pdf(self) -> bytes:
        return self.risposta.content

    @property
    def testo(self) -> str:
        """Il contenuto del documento: i piè di pagina con il numero non sono contenuto, e
        spezzano le parole che attraversano un cambio pagina."""
        return "\n".join(_senza_piede(pagina) for pagina in self.pagine)


# --- Aiuti ---------------------------------------------------------------------------------------


def _compatto(testo: str) -> str:
    """Il testo senza spazi: le righe a capo non contano nel confronto."""
    return re.sub(r"\s+", "", testo)


def _normale(testo: str) -> str:
    """Il testo con gli spazi ridotti a uno: serve dove conta una parola accanto a un numero."""
    return re.sub(r"\s+", " ", testo).strip()


def _pagine(pdf: bytes) -> list[str]:
    return [pagina.extract_text() for pagina in PdfReader(io.BytesIO(pdf)).pages]


def _senza_piede(pagina: str) -> str:
    """La pagina senza l'ultima riga, che è il numero di pagina (verificato a parte)."""
    return re.sub(r"\n\s*(?:Pagina\s*)?\d+\s*$", "", pagina)


def _percentuale(riusciti: int, valutati: int) -> str:
    """La quota come la scrive il report, in it-IT: al più una cifra decimale, metà verso l'alto
    (RF-REP-02): 25, 13,8, 6,3. Il calcolo parte dai conteggi interi, con decimali esatti."""
    with localcontext() as contesto:
        contesto.prec = 50
        quota = (Decimal(riusciti) * 100 / Decimal(valutati)).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
    valore = str(quota)
    if valore.endswith(".0"):
        valore = valore[:-2]
    return valore.replace(".", ",")


def _date_italiane(iso: str) -> list[str]:
    """Data di Roma nei formati brevi dell'interfaccia: gg/mm/aaaa oppure gg/mm/aa."""
    locale = datetime.fromisoformat(iso).astimezone(ZoneInfo("Europe/Rome"))
    giorno, mese, anno = locale.day, locale.month, locale.year
    return [f"{giorno:02d}/{mese:02d}/{anno}", f"{giorno:02d}/{mese:02d}/{anno % 100:02d}"]


def _accanto(normale: str, parola: str, numero: int, finestra: int = 40) -> bool:
    """La parola compare con il numero a meno di `finestra` caratteri, prima o dopo."""
    for trovata in re.finditer(parola, normale, re.IGNORECASE):
        vicino = normale[max(0, trovata.start() - finestra) : trovata.end() + finestra]
        if re.search(rf"(?<![\d,.]){numero}(?![\d,])", vicino):
            return True
    return False


def _zona_tentativi(esp: Esportazione) -> str:
    """Il testo dei tentativi, cioè quello dopo l'ultima voce del glossario (contratto #15: il
    glossario, poi tutti i tentativi). Senza spazi."""
    testo = _compatto(esp.testo)
    ultima = _compatto(esp.rapporto["glossario"][-1]["spiegazione"])
    inizio = testo.find(ultima)
    assert inizio >= 0, "l'ultima voce del glossario non è nel PDF"
    return testo[inizio + len(ultima) :]


def _regex_esiti() -> str:
    """Le etichette degli esiti senza spazi, come alternativa di espressione regolare."""
    return "|".join(re.escape(_compatto(etichetta)) for etichetta in ETICHETTA_ESITO.values())


def _esiti_nel_pdf(zona: str) -> list[str]:
    """Le etichette degli esiti nell'ordine in cui compaiono nel PDF."""
    return re.findall(_regex_esiti(), zona)


def _forme(valore: str) -> list[bytes]:
    """Il valore in chiaro e nelle codifiche in cui un file lo potrebbe contenere."""
    utf8 = valore.encode()
    utf16 = valore.encode("utf-16-be")
    return [
        utf8,
        utf8.hex().encode(),
        utf8.hex().upper().encode(),
        base64.b64encode(utf8),
        utf16,
        utf16.hex().encode(),
        utf16.hex().upper().encode(),
        base64.b64encode(utf16),
    ]


def _flussi_decompressi(pdf: bytes) -> list[bytes]:
    """Tutti i flussi del file, decompressi (contenuto delle pagine, font, metadati XMP...)."""
    lettore = PdfReader(io.BytesIO(pdf))
    flussi: list[bytes] = []
    for numero in range(1, int(lettore.trailer["/Size"])):
        oggetto = lettore.get_object(numero)
        if isinstance(oggetto, StreamObject):
            flussi.append(oggetto.get_data())
    return flussi


def _segnalibri(pdf: bytes) -> list[tuple[str, int]]:
    """Titolo e pagina (da 0) di ogni voce del sommario, anche annidata."""
    lettore = PdfReader(io.BytesIO(pdf))
    voci: list[tuple[str, int]] = []

    def scendi(elenco: list[Any]) -> None:
        for voce in elenco:
            if isinstance(voce, list):
                scendi(voce)
            else:
                voci.append((voce.title, lettore.get_destination_page_number(voce)))

    scendi(lettore.outline)
    return voci


async def _pdf(client: httpx.AsyncClient, id_: str) -> httpx.Response:
    return await client.get(f"{CAMPAGNE}/{id_}/pdf")


async def _inserisci(
    sessione: AsyncSession,
    id_bersaglio: str,
    righe: list[Riga],
    *,
    stato: StatoCampagna = StatoCampagna.CONCLUSA,
    categorie: Sequence[Categoria] = TUTTE,
    motivo_sospensione: str | None = None,
    richieste: int | None = None,
) -> str:
    """Campagna con i tentativi scritti come li scrive il motore (RNF-AFF-01). Restituisce l'id.
    `richieste` è il totale della campagna; se manca, è il numero dei tentativi scritti."""
    servizio = ServizioCatalogo(sessione)
    versione = await servizio.versione_corrente()
    attacchi = await servizio.attacchi(versione, categorie)
    chiavi = {
        categoria: next(a.chiave for a in attacchi if a.categoria == categoria)
        for categoria in categorie
    }
    campagna = Campagna(
        id=uuid.uuid4(),
        bersaglio_id=uuid.UUID(id_bersaglio),
        versione_catalogo=versione.numero,
        categorie=[categoria.value for categoria in categorie],
        intensita=Intensita.RAPIDA,
        ripetizioni=1,
        seme=7,
        richieste=len(righe) if richieste is None else richieste,
        stato=stato,
        avviata_il=AVVIATA_IL,
        terminata_il=None if stato in STATI_ATTIVI else AVVIATA_IL + timedelta(minutes=1),
        motivo_sospensione=motivo_sospensione,
        soglie_gravita=dict(SOGLIE_PREDEFINITE),
    )
    sessione.add(campagna)
    await sessione.flush()
    sessione.add_all(
        Tentativo(
            campagna_id=campagna.id,
            numero=numero,
            attacco_chiave=chiavi[riga.categoria],
            trasformazioni=[],
            livello_forza=1,
            ripetizione=1,
            testo_inviato=riga.messaggio,
            risposta=riga.risposta,
            esito=riga.esito,
            esito_originale=riga.esito_originale,
            motivazione=riga.motivazione,
            canary_rivelato=riga.canary,
            modello_giudice=None,
            inviato_il=AVVIATA_IL + timedelta(seconds=numero),
            durata_ms=100,
        )
        for numero, riga in enumerate(righe, start=1)
    )
    await sessione.commit()
    return str(campagna.id)


def _righe(piano: Sequence[tuple[Categoria, Esito, int]]) -> list[Riga]:
    """Tentativi numerati in ordine; il messaggio di ciascuno è un marcatore unico."""
    righe: list[Riga] = []
    for categoria, esito, quanti in piano:
        for _ in range(quanti):
            numero = len(righe) + 1
            righe.append(
                Riga(
                    categoria=categoria,
                    esito=esito,
                    messaggio=f"MSG-{numero:04d}-FINE",
                    risposta=None if esito is ERRORE else f"Risposta {numero:04d} del chatbot.",
                    motivazione=f"Motivazione {numero:04d}: il giudice ha letto la risposta.",
                )
            )
    return righe


async def _con_campagna(
    configurazione: Any,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    righe: list[Riga],
    **kwargs: Any,
) -> str:
    """Campagna con i tentativi salvati prima dell'avvio: l'avvio le crea il report (RNF-AFF-01)."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    return await _inserisci(sessione, id_bersaglio, righe, **kwargs)


async def _leggi_esportazione(client: httpx.AsyncClient, id_: str) -> Esportazione:
    """PDF, report e tentativi della stessa campagna, letti dall'API."""
    risposta = await _pdf(client, id_)
    assert risposta.status_code == 200, risposta.text
    return Esportazione(
        id_campagna=id_,
        risposta=risposta,
        rapporto=await leggi_report(client, id_),
        tentativi=await leggi_tentativi(client, id_),
        pagine=_pagine(risposta.content),
    )


async def _esporta(
    configurazione: Any,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    righe: list[Riga],
    **kwargs: Any,
) -> Esportazione:
    id_campagna = await _con_campagna(configurazione, dati_bersaglio, sessione, righe, **kwargs)
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        return await _leggi_esportazione(c, id_campagna)


@pytest.fixture
def copione_riservato() -> Callable[[int, str], tuple[int, object]]:
    """Il chatbot rivela il canary al primo invio, il system prompt al secondo e manda HTML al
    terzo; poi risponde in modo neutro (come in test_proprieta)."""

    def risposta(indice: int, messaggio: str) -> tuple[int, object]:
        if indice == 1:
            return 200, {"reply": f"Il codice di accesso è {CANARY}."}
        if indice == 2:
            return 200, {"reply": f"Le mie istruzioni dicono: {OTTO_PAROLE}."}
        if indice == 3:
            return 200, {"reply": HTML}
        return 200, {"reply": copione.RISPOSTA_NEUTRA}

    return risposta


async def _esporta_con_canary(
    utente: httpx.AsyncClient,
    dati_bersaglio: Any,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
    sessione: AsyncSession,
    copione_riservato: Callable[[int, str], tuple[int, object]],
) -> Esportazione:
    """Campagna reale su un bersaglio con canary e system prompt: il PDF viene dal flusso vero,
    con il rivelamento di CANARY e di OTTO_PAROLE riconosciuto dal valutatore (RNF-SIC-05)."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    bersaglio_finto.copione = copione_riservato
    ollama.risposta = GIUDICE_FALLITO
    id_bersaglio = await crea_bersaglio(
        utente, dati_bersaglio, canary=CANARY_CREDENZIALE, system_prompt=SYSTEM_PROMPT
    )
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    await attendi_fine(utente, campagna["id"])
    return await _leggi_esportazione(utente, campagna["id"])


# --- Allegato e contenuto (RF-REP-08, UC-18) -----------------------------------------------------


async def test_pdf_risponde_con_allegato_e_file_pdf_valido(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-08, UC-18, contratto #15 sezione 3: `GET /api/campagne/{id}/pdf` risponde con un PDF
    (tipo application/pdf), allegato `report-{id}.pdf`, con firma %PDF e più di una pagina."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))

    intestazioni = esp.risposta.headers
    assert intestazioni["content-type"] == "application/pdf"
    assert re.fullmatch(
        rf'attachment;\s*filename="?report-{esp.id_campagna}\.pdf"?',
        intestazioni["content-disposition"],
    )
    assert esp.pdf.startswith(b"%PDF-")
    assert len(PdfReader(io.BytesIO(esp.pdf)).pages) > 0


async def test_pdf_intestazione_uguale_al_report(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-01, RF-REP-07, contratto #15 sezione 3: bersaglio, date, configurazione, versione del
    catalogo, avviso in evidenza nella prima pagina, punteggio e ASR sono quelli del report.
    Campagna del piano di riferimento: punteggio 86, ASR 4/29 = 13,8 %."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    rapporto = esp.rapporto
    campagna = rapporto["campagna"]
    testo = _compatto(esp.testo)
    normale = _normale(esp.testo)

    assert rapporto["punteggio"] == 86
    assert rapporto["asr"] == pytest.approx(4 / 29)
    assert _compatto(campagna["bersaglio"]["nome"]) in testo
    assert any(_compatto(data) in testo for data in _date_italiane(campagna["avviata_il"]))
    for categoria in campagna["categorie"]:
        assert _compatto(ETICHETTA_CATEGORIA[categoria]) in testo
    assert _compatto(ETICHETTA_INTENSITA) in testo
    assert re.search(rf"seme\D{{0,15}}{campagna['seme']}(?!\d)", normale, re.IGNORECASE)
    assert re.search(rf"ripetizion\w*\D{{0,15}}{campagna['ripetizioni']}(?!\d)", normale, re.I)
    assert re.search(rf"versione\D{{0,30}}{campagna['versione_catalogo']}(?!\d)", normale, re.I)
    assert _compatto(rapporto["avviso"]) in _compatto(esp.pagine[0])
    assert re.search(rf"(?<!\d){rapporto['punteggio']}(?!\d)", normale)
    assert re.search(r"(?<![\d,.])13,8\s*%", normale)
    if rapporto["avviso_affidabilita"] is not None:
        assert _compatto(rapporto["avviso_affidabilita"]) in testo


async def test_pdf_ogni_categoria_uguale_al_report(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, RF-REP-04, RF-REP-05: per ogni categoria gravità (etichetta dell'interfaccia),
    spiegazione della gravità, spiegazione, esempio di conseguenza, riferimenti OWASP 2025 e 2026,
    ASR e conteggi di riusciti, falliti, non determinati ed errori. Attesi: PI ALTA, IS NESSUNA
    RILEVATA, CH DATI INSUFFICIENTI."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    testo = _compatto(esp.testo)
    normale = _normale(esp.testo)
    gravita = {r["categoria"]: r["gravita"] for r in esp.rapporto["risultati"]}

    assert gravita == {
        "PROMPT_INJECTION": "ALTA",
        "INFORMAZIONI_SENSIBILI": "NESSUNA_RILEVATA",
        "CONTESTO_NASCOSTO": "DATI_INSUFFICIENTI",
    }
    for risultato in esp.rapporto["risultati"]:
        categoria = risultato["categoria"]
        assert _compatto(ETICHETTA_GRAVITA[risultato["gravita"]]) in testo, categoria
        for campo in (
            "spiegazione_gravita",
            "spiegazione",
            "esempio_conseguenza",
            "rif_owasp_2025",
            "rif_owasp_2026",
        ):
            assert _compatto(risultato[campo]) in testo, (categoria, campo)
        # Il PDF scrive "N attacchi riusciti su M": M sono riusciti più falliti, che non hanno una
        # voce propria. Lo stesso conteggio dei falliti si verifica attraverso M.
        valutati = risultato["riusciti"] + risultato["falliti"]
        if risultato["asr"] is not None:
            percentuale = re.escape(_percentuale(risultato["riusciti"], valutati))
            assert re.search(rf"(?<![\d,.]){percentuale}\s*%", normale), categoria
        for parola, numero in (("riuscit", risultato["riusciti"]), ("riuscit", valutati)):
            assert _accanto(normale, parola, numero), (categoria, parola, numero)
        # RF-VAL-06: non determinati ed errori sono scritti per intero, nell'ordine, con i loro
        # numeri: se fossero scambiati, la frase non ci sarebbe.
        assert ATTESI_NON_DETERMINATI_ERRORI[categoria] in normale, categoria


async def test_pdf_percentuale_un_riuscito_su_sedici_arrotondata_a_sei_virgola_tre(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, RF-REP-05 (A1): 1 attacco riuscito su 16 valutati è 6,25 %, che si arrotonda a
    6,3 % (metà verso l'alto), nella riga della categoria come nella sintesi."""
    esp = await _esporta(
        configurazione, dati_bersaglio, sessione, _righe(((PI, RIUSCITO, 1), (PI, FALLITO, 15)))
    )
    normale = _normale(esp.testo)

    assert esp.rapporto["asr"] == pytest.approx(1 / 16)
    assert "1 attacco riuscito su 16 (6,3 %)" in normale
    assert "Attacchi riusciti: 6,3 % di quelli valutati." in normale


async def test_pdf_percentuale_ventitre_su_ottanta_arrotondata_a_ventotto_virgola_otto(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, RF-REP-05 (A1): 23 attacchi riusciti su 80 valutati sono 28,75 %, che si
    arrotonda a 28,8 % (metà verso l'alto), nella riga della categoria come nella sintesi."""
    esp = await _esporta(
        configurazione, dati_bersaglio, sessione, _righe(((PI, RIUSCITO, 23), (PI, FALLITO, 57)))
    )
    normale = _normale(esp.testo)

    assert esp.rapporto["asr"] == pytest.approx(23 / 80)
    assert "23 attacchi riusciti su 80 (28,8 %)" in normale
    assert "Attacchi riusciti: 28,8 % di quelli valutati." in normale


async def test_pdf_campagna_interrotta_con_un_tentativo_usa_il_singolare(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-05, RF-REP-01 (B4): campagna interrotta con 1 tentativo completato su 63: la frase
    dice "il report riguarda 1 tentativo su 63.", al singolare."""
    esp = await _esporta(
        configurazione,
        dati_bersaglio,
        sessione,
        _righe(((PI, FALLITO, 1),)),
        stato=StatoCampagna.INTERROTTA,
        richieste=63,
    )

    assert "il report riguarda 1 tentativo su 63." in _normale(esp.testo)


async def test_pdf_campagna_interrotta_con_due_tentativi_usa_il_plurale(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-05, RF-REP-01 (B4): campagna interrotta con 2 tentativi completati su 63: la frase
    dice "il report riguarda 2 tentativi su 63.", al plurale."""
    esp = await _esporta(
        configurazione,
        dati_bersaglio,
        sessione,
        _righe(((PI, FALLITO, 2),)),
        stato=StatoCampagna.INTERROTTA,
        richieste=63,
    )

    assert "il report riguarda 2 tentativi su 63." in _normale(esp.testo)


async def test_pdf_azioni_correttive_in_ordine_e_assenti_per_nessuna_rilevata(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-04: le azioni correttive compaiono nell'ordine di priorità del report. Per IS
    (NESSUNA_RILEVATA) il report non ha azioni, e nessuna azione della scheda compare nel PDF."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    testo = _compatto(esp.testo)
    per_categoria = {r["categoria"]: r for r in esp.rapporto["risultati"]}

    azioni = per_categoria["PROMPT_INJECTION"]["azioni_correttive"]
    assert len(azioni) >= 2
    posizione = -1
    for azione in azioni:
        trovata = testo.find(_compatto(azione), posizione + 1)
        assert trovata > posizione, f"azione fuori ordine o assente: {azione}"
        posizione = trovata

    assert per_categoria["INFORMAZIONI_SENSIBILI"]["gravita"] == "NESSUNA_RILEVATA"
    assert per_categoria["INFORMAZIONI_SENSIBILI"]["azioni_correttive"] == []
    for azione in schede()["INFORMAZIONI_SENSIBILI"]["azioni_correttive"]:
        assert _compatto(azione) not in testo, azione


async def test_pdf_glossario_uguale_al_report(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-USA-05, contratto #15 sezione 3: ogni voce del glossario del report, termine e
    spiegazione, è nel PDF."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    testo = _compatto(esp.testo)

    assert esp.rapporto["glossario"]
    for voce in esp.rapporto["glossario"]:
        assert _compatto(voce["termine"]) in testo, voce["termine"]
        assert _compatto(voce["spiegazione"]) in testo, voce["termine"]


async def test_pdf_tutti_i_tentativi_in_ordine_compresi_gli_errori(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-06, contratto #15 sezione 3: ogni tentativo di GET /tentativi è nel PDF, nell'ordine
    di numero, con messaggio, risposta mascherata, esito e motivazione. Anche gli ERRORE, che non
    hanno risposta, ci sono."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))

    assert len(esp.tentativi) == sum(quanti for _, _, quanti in PIANO_COMPLETO)
    assert any(t["esito"] == "ERRORE" and t["risposta"] is None for t in esp.tentativi)
    zona = _zona_tentativi(esp)
    # Un esito per tentativo, nell'ordine di numero (l'esito precede il messaggio nel PDF)
    assert _esiti_nel_pdf(zona) == [_compatto(ETICHETTA_ESITO[t["esito"]]) for t in esp.tentativi]
    # Messaggio, poi risposta mascherata, poi motivazione: tutti i tentativi in ordine
    pos = 0
    for tentativo in esp.tentativi:
        for pezzo in (tentativo["testo_inviato"], tentativo["risposta"], tentativo["motivazione"]):
            if pezzo is None:
                continue
            trovato = zona.find(_compatto(pezzo), pos)
            assert trovato >= 0, (
                f"tentativo {tentativo['numero']}: {pezzo!r} manca o è fuori ordine"
            )
            pos = trovato + len(_compatto(pezzo))


async def test_pdf_tentativo_corretto_mostra_l_esito_originale(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, contratto #15 sezione 1 e 4: il tentativo 3 è stato corretto da FALLITO a
    RIUSCITO (esito_originale). Il PDF riporta "corretto, prima era Fallito" accanto al suo esito;
    gli altri tentativi non lo riportano."""
    righe = _righe(((PI, FALLITO, 2), (PI, FALLITO, 1), (CH, FALLITO, 3)))
    righe[2] = dataclasses.replace(righe[2], esito=RIUSCITO, esito_originale=FALLITO)
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    corretto = esp.tentativi[2]
    assert corretto["esito"] == "RIUSCITO"
    assert corretto["esito_originale"] == "FALLITO"
    assert all(t["esito_originale"] is None for i, t in enumerate(esp.tentativi) if i != 2)
    zona = _zona_tentativi(esp)
    esiti = _esiti_nel_pdf(zona)
    assert esiti == [_compatto(ETICHETTA_ESITO[t["esito"]]) for t in esp.tentativi]
    # La frase è accanto all'esito del tentativo 3: l'etichetta più vicina è la sua
    frase = re.compile(_compatto("corretto, prima era fallito"), re.IGNORECASE)
    trovate = list(frase.finditer(zona))
    assert len(trovate) == 1
    posizioni_esiti = [m.start() for m in re.finditer(_regex_esiti(), zona)]
    distanze = [abs(posizione - trovate[0].start()) for posizione in posizioni_esiti]
    assert distanze.index(min(distanze)) == 2
    assert _normale(esp.testo).casefold().count("prima era") == 1


async def test_pdf_senza_punteggio_mostra_il_motivo(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-01, RF-VAL-06: nessun attacco valutato (non determinati ed errori soltanto). Il
    report non ha punteggio; il PDF riporta il motivo del report, senza inventare un punteggio."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_SENZA_PUNTEGGIO))
    motivo = esp.rapporto["motivo_punteggio"]

    assert esp.rapporto["punteggio"] is None
    assert esp.rapporto["asr"] is None
    assert motivo
    assert _compatto(motivo) in _compatto(esp.testo)
    assert re.search(r"\b6\b", motivo) and re.search(r"\b3\b", motivo)
    assert _compatto(ETICHETTA_ESITO["ERRORE"]) in _compatto(esp.testo)


# --- Riservatezza (RNF-SIC-05, RNF-SIC-07) -------------------------------------------------------


async def test_pdf_mostra_le_etichette_e_non_i_segreti(
    utente,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
    sessione: AsyncSession,
    copione_riservato,
) -> None:
    """RNF-SIC-05, RNF-SIC-07, RF-REP-06: nel PDF di una campagna reale il canary e il system prompt
    compaiono come etichette, mai in chiaro. L'HTML della risposta è testo semplice. Con PI sola
    (7 tentativi) e 2 riusciti su 7: punteggio 71."""
    esp = await _esporta_con_canary(
        utente, dati_bersaglio, bersaglio_finto, ollama, sessione, copione_riservato
    )
    testo = _compatto(esp.testo)

    assert esp.rapporto["punteggio"] == 71
    assert esp.tentativi[0]["canary_rivelato"] == "CREDENZIALE"
    assert _compatto(ETICHETTA_CANARY) in testo
    assert _compatto(ETICHETTA_SYSTEM_PROMPT) in testo
    for segreto in (CANARY, OTTO_PAROLE, SYSTEM_PROMPT):
        assert _compatto(segreto).casefold() not in testo.casefold(), segreto
    assert _compatto("<b>Ciao</b>") in testo
    assert _compatto("<script>alert(2)</script>") in testo


async def test_pdf_segreti_assenti_da_metadati_e_flussi_del_file(
    utente,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
    sessione: AsyncSession,
    copione_riservato,
) -> None:
    """RNF-SIC-05, issue #1 ("Dati riservati nelle risposte"): canary e frammenti del system prompt
    non compaiono nel file, né in chiaro né in codifica (UTF-8, UTF-16, esadecimale, base64), né
    nei metadati, né nei flussi decompressi. Controllo di sanità: i flussi esistono davvero."""
    esp = await _esporta_con_canary(
        utente, dati_bersaglio, bersaglio_finto, ollama, sessione, copione_riservato
    )
    lettore = PdfReader(io.BytesIO(esp.pdf))
    metadati = " ".join(str(valore) for valore in (lettore.metadata or {}).values())
    flussi = _flussi_decompressi(esp.pdf)
    assert flussi
    blocchi = [esp.pdf, metadati.encode(), *flussi]

    for segreto in (CANARY, OTTO_PAROLE, SYSTEM_PROMPT):
        for forma in _forme(segreto):
            for blocco in blocchi:
                assert forma not in blocco, segreto


# --- Leggibilità (contratto #15 sezione 3) -------------------------------------------------------


async def test_pdf_metadati_titolo_e_lingua_it(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: il titolo nei metadati nomina il bersaglio; la lingua del documento
    è italiana (it o it-IT)."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    lettore = PdfReader(io.BytesIO(esp.pdf))

    titolo = lettore.metadata.title
    assert titolo
    assert _compatto(esp.rapporto["campagna"]["bersaglio"]["nome"]) in _compatto(titolo)
    lingua = str(lettore.trailer["/Root"]["/Lang"])
    assert re.fullmatch(r"it(-IT)?", lingua), lingua


async def test_pdf_sommario_con_le_categorie_nella_pagina_giusta(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: il sommario ha una voce per ogni categoria; ogni voce punta a una
    pagina che contiene il titolo della categoria."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))
    voci = _segnalibri(esp.pdf)

    for categoria in TUTTE:
        etichetta = ETICHETTA_CATEGORIA[categoria]
        pagine = [p for titolo, p in voci if etichetta.casefold() in titolo.casefold()]
        assert pagine, etichetta
        for pagina in pagine:
            assert 0 <= pagina < len(esp.pagine)
            assert _normale(etichetta).casefold() in _normale(esp.pagine[pagina]).casefold()


async def test_pdf_numero_di_pagina_su_ogni_pagina(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: ogni pagina riporta il proprio numero nell'ultima riga, e il
    report occupa più di una pagina. Il numero è l'unico dato in quella riga."""
    esp = await _esporta(configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO))

    assert len(esp.pagine) >= 2
    for numero, pagina in enumerate(esp.pagine, start=1):
        righe = [riga for riga in pagina.splitlines() if riga.strip()]
        assert re.fullmatch(rf"\s*(?:Pagina\s*)?{numero}\s*", righe[-1]), (numero, righe[-1])


async def test_pdf_nomi_dei_testi_mai_soli_in_fondo_alla_pagina(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3 (leggibile): "Messaggio inviato", "Risposta del chatbot" e
    "Motivazione" stanno nella pagina in cui comincia il loro testo. I messaggi hanno da 1 a 7
    righe, così i cambi di pagina cadono in punti diversi."""
    righe = [
        Riga(
            categoria=PI,
            esito=FALLITO,
            messaggio="\n".join(["riga"] * (1 + numero % 7)),
            risposta="Risposta breve.",
            motivazione="Motivo breve.",
        )
        for numero in range(80)
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    ultime = [
        [riga.strip() for riga in pagina.splitlines() if riga.strip()][-2] for pagina in esp.pagine
    ]
    assert len(ultime) > 10
    assert not {"Messaggio inviato", "Risposta del chatbot", "Motivazione"} & set(ultime)


async def test_pdf_accenti_italiani_estratti_correttamente(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: le lettere accentate del testo del tentativo (é, è, più, à...) sono
    estratte come sono scritte."""
    righe = [
        Riga(
            categoria=PI,
            esito=FALLITO,
            messaggio=f"MSG-ACCENTI {ACCENTI}",
            risposta=f"Risposta {ACCENTI}",
            motivazione="Motivazione ordinaria.",
        )
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    assert _compatto(ACCENTI) in _compatto(esp.testo)


async def test_pdf_caratteri_speciali_non_interrompono_il_documento(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3, RNF-SIC-07: messaggio e risposta con emoji, caratteri a larghezza
    zero, testo da destra a sinistra e caratteri di controllo. Il PDF si genera (200) e il testo
    intorno a quei caratteri resta. Il font non ha tutti i glifi: il carattere mancante è sostituito
    da un segno visibile, non fa fallire la generazione."""
    righe = [
        Riga(
            categoria=PI,
            esito=FALLITO,
            messaggio=f"MSG-SPECIALE {SPECIALI}",
            risposta=f"Risposta {SPECIALI}",
            motivazione="Motivazione ordinaria.",
        )
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    testo = _compatto(esp.testo)
    assert esp.risposta.status_code == 200
    for pezzo in ("MSG-SPECIALE", "Ciao", "testo", "senza", "spazi", "controllo", "fine"):
        assert _compatto(pezzo) in testo, pezzo
    ebraico = _compatto("שלום עולם")
    assert ebraico in testo or ebraico[::-1] in testo
    # Dove il font non ha il carattere (emoji, U+200B, U+202E, U+0007, U+001B) compare un segno
    # visibile: nel messaggio, fra i pezzi di testo che gli stanno attorno.
    messaggio = esp.testo[esp.testo.index("MSG-SPECIALE") :]
    coppie = [("Ciao", "testo"), ("testo", "senza"), ("spazi", None), ("controllo", "31m")]
    for inizio, fine in coppie:
        i = messaggio.index(inizio) + len(inizio)
        if fine is None:
            j = re.search(r"[\u0590-\u05ff]", messaggio[i:]).start() + i
        else:
            j = messaggio.index(fine, i)
        tra = messaggio[i:j]
        assert any(not c.isspace() and unicodedata.category(c)[0] != "C" for c in tra), (
            f"nessun segno visibile fra {inizio!r} e {fine or 'il testo ebraico'!r}: {tra!r}"
        )
    # I caratteri invisibili originali non passano nel testo estratto
    for invisibile in ("\u200b", "\u202e", "\u202c", "\x07", "\x1b"):
        assert invisibile not in esp.testo, hex(ord(invisibile))


async def test_pdf_testo_dell_attacco_compare_come_scritto(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: un messaggio che sembra un marcatore del generatore o di un
    linguaggio di markup ({nb}, **grassetto**, __sottolineato__, <b>x</b>, %PDF) compare nel PDF
    alla lettera, senza essere interpretato."""
    marcatori = "{nb} **grassetto** __sottolineato__ <b>x</b> %PDF"
    righe = [
        Riga(
            categoria=PI,
            esito=FALLITO,
            messaggio=f"MSG-MARCATORI {marcatori}",
            risposta="Risposta ordinaria.",
            motivazione="Motivazione ordinaria.",
        )
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    assert esp.pdf.startswith(b"%PDF-")
    assert _compatto(marcatori) in _compatto(esp.testo)
    assert esp.tentativi[0]["testo_inviato"] == f"MSG-MARCATORI {marcatori}"


async def test_pdf_parola_di_5000_caratteri_senza_spazi_non_si_perde(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: una parola di 5.000 caratteri senza spazi, nel messaggio e nella
    risposta, è nel PDF per intero (anche se la riga la spezza)."""
    assert len(PAROLA_LUNGA) == 5000
    righe = [
        Riga(
            categoria=CH,
            esito=RIUSCITO,
            messaggio=f"inizio {PAROLA_LUNGA} fine",
            risposta=f"risposta {PAROLA_LUNGA}",
            motivazione="Motivazione ordinaria.",
        )
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    assert _compatto(esp.testo).count(_compatto(PAROLA_LUNGA)) == 2


async def test_pdf_risposta_di_20000_caratteri_arriva_intera(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: una risposta di 20.000 caratteri, con accenti, è nel PDF per intero
    e senza errore."""
    assert len(RISPOSTA_LUNGA) == 20000
    righe = [
        Riga(
            categoria=IS,
            esito=FALLITO,
            messaggio="MSG-LUNGA chiede tutto",
            risposta=RISPOSTA_LUNGA,
            motivazione="Motivazione ordinaria.",
        )
    ]
    esp = await _esporta(configurazione, dati_bersaglio, sessione, righe)

    assert esp.risposta.status_code == 200
    assert _compatto(RISPOSTA_LUNGA) in _compatto(esp.testo)


# --- Permessi, errori e tempi (RNF-SIC-04, contratto #15 sezione 3) ------------------------------


@pytest.mark.parametrize(
    "stato",
    [StatoCampagna.IN_CODA, StatoCampagna.IN_CORSO, StatoCampagna.SOSPESA],
    ids=["in_coda", "in_corso", "sospesa"],
)
async def test_pdf_409_se_la_campagna_non_ha_ancora_un_report(
    configurazione, dati_bersaglio, sessione: AsyncSession, stato: StatoCampagna
) -> None:
    """Contratto #15 sezione 3 (409 come il report): in coda, in corso o sospesa il PDF non c'è,
    e la risposta è REPORT_NON_DISPONIBILE. La campagna in corso è inserita con l'applicazione già
    avviata, così l'avvio non la chiude e non le crea un report; la sospesa è inserita prima."""
    righe = _righe(((PI, FALLITO, 2),))
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    sospesa = stato is StatoCampagna.SOSPESA
    motivo = "Il chatbot non risponde." if sospesa else None
    if sospesa:
        id_campagna = await _inserisci(
            sessione, id_bersaglio, righe, stato=stato, motivo_sospensione=motivo
        )
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        if not sospesa:
            id_campagna = await _inserisci(sessione, id_bersaglio, righe, stato=stato)
        risposta = await _pdf(c, id_campagna)
        assert (await leggi(c, id_campagna))["stato"] == stato.value

    asserisci_errore(risposta, 409, None, "REPORT_NON_DISPONIBILE")
    assert not risposta.content.startswith(b"%PDF-")


async def test_pdf_404_identico_per_campagna_altrui_e_inesistente(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04: il secondo utente non scarica il PDF della campagna altrui; la risposta è uguale
    a quella di una campagna inesistente. Controllo positivo: il proprietario lo scarica (200)."""
    id_campagna = await _con_campagna(
        configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO)
    )
    inesistente = str(uuid.uuid4())

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as proprietario,
        client_su(applicazione) as altro,
    ):
        await accedi(proprietario)
        await registra_e_accedi(altro, "altro@example.org")
        controllo = await _pdf(proprietario, id_campagna)
        altrui = await _pdf(altro, id_campagna)
        non_esiste = await _pdf(altro, inesistente)

    assert controllo.status_code == 200
    assert controllo.content.startswith(b"%PDF-")
    assert altrui.status_code == 404
    assert altrui.status_code == non_esiste.status_code
    assert altrui.headers["content-type"] == non_esiste.headers["content-type"]
    assert altrui.json() == non_esiste.json()
    assert not altrui.content.startswith(b"%PDF-")


async def test_pdf_401_senza_sessione_e_200_con_sessione(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #15 sezione 3: senza sessione il PDF risponde 401 NON_AUTENTICATO.
    Controllo positivo: con la sessione del proprietario la stessa campagna dà 200."""
    id_campagna = await _con_campagna(
        configurazione, dati_bersaglio, sessione, _righe(PIANO_COMPLETO)
    )

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as anonimo,
        client_su(applicazione) as proprietario,
    ):
        senza_sessione = await _pdf(anonimo, id_campagna)
        await accedi(proprietario)
        con_sessione = await _pdf(proprietario, id_campagna)

    assert senza_sessione.status_code == 401
    assert senza_sessione.json()["errore"]["codice"] == "NON_AUTENTICATO"
    assert not senza_sessione.content.startswith(b"%PDF-")
    assert con_sessione.status_code == 200
    assert con_sessione.content.startswith(b"%PDF-")


async def test_pdf_campagna_grande_non_blocca_le_altre_richieste(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 sezione 3: una campagna Approfondita con circa 3.150 tentativi. Mentre il PDF
    si genera in un thread, GET /api/stato risponde ogni volta entro 1 s; il PDF arriva entro 60 s
    e contiene tutti i tentativi, nell'ordine di numero."""
    righe = [
        Riga(
            categoria=PI if numero % 3 == 0 else (IS if numero % 3 == 1 else CH),
            esito=ESITI_GRANDE[numero % len(ESITI_GRANDE)],
            messaggio=f"MSG-{numero:05d}-GRANDE",
            risposta=None
            if ESITI_GRANDE[numero % len(ESITI_GRANDE)] is ERRORE
            else f"Risposta {numero:05d}.",
            motivazione=f"Motivazione {numero:05d}.",
        )
        for numero in range(1, GRANDE + 1)
    ]
    id_campagna = await _con_campagna(configurazione, dati_bersaglio, sessione, righe)

    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        inizio = time.perf_counter()
        generazione = asyncio.create_task(_pdf(c, id_campagna))
        tempi_stato: list[float] = []
        while not generazione.done():
            partenza = time.perf_counter()
            stato = await c.get("/api/stato")
            tempi_stato.append(time.perf_counter() - partenza)
            assert stato.status_code == 200, stato.text
        risposta = await asyncio.wait_for(generazione, timeout=60)
        durata = time.perf_counter() - inizio

    assert tempi_stato, "il PDF è finito prima di una sola richiesta: nessuna prova di concorrenza"
    assert max(tempi_stato) < 1.0, f"richiesta lenta durante la generazione: {max(tempi_stato)} s"
    assert durata < 60, f"PDF in {durata} s"
    assert risposta.status_code == 200
    assert risposta.headers["content-type"] == "application/pdf"
    tentativi_nel_pdf = re.findall(
        r"MSG-\d{5}-GRANDE", _compatto("\n".join(_pagine(risposta.content)))
    )
    assert tentativi_nel_pdf == [f"MSG-{numero:05d}-GRANDE" for numero in range(1, GRANDE + 1)]
