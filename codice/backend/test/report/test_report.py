"""Report di una campagna, visto dall'API (ticket #10).

Fonti: RF-REP-01 (punteggio 100 x (1 - ASR complessivo) arrotondato, per campagne CONCLUSE e
INTERROTTE, visibile appena lo stato è terminale), RF-REP-02 e Tabella della gravità (gravità per
categoria, nell'ordine di valutazione, soglie della campagna all'avvio), RF-REP-04 (spiegazione,
esempio di conseguenza, azioni correttive in ordine di priorità, solo se non c'è nessuna
vulnerabilità), RF-REP-05 (riferimenti OWASP 2025 e 2026), RF-REP-07 (avviso sempre presente),
RF-VAL-06 (ASR su riusciti e falliti; non determinati ed errori a parte), RF-CMP-05 e RF-CMP-07
(campagne reali con il chatbot a copione), RNF-AFF-01 (all'avvio le campagne in corso diventano
INTERROTTA e ricevono il report; un report esistente non cambia), contratto #10 (409
REPORT_NON_DISPONIBILE; punteggio di GET /api/bersagli).

I valori attesi sono calcolati a mano nei commenti e scritti come letterali.
"""

import asyncio
import re
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import Tentativo
from promptshield.enumerazioni import Categoria, StatoCampagna, TipoCanary
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.finti.ollama import OllamaFinto
from test.report.aiuti import (
    CHIAVI_RISULTATO,
    GIUDICE_FALLITO,
    GIUDICE_RIUSCITO,
    MESSAGGIO_SENZA_TENTATIVI,
    OWASP,
    Conteggio,
    accedi,
    campagna_salvata,
    crea_utente_e_bersaglio,
    imposta_soglie,
    leggi_report,
    per_categoria,
    rapporto_dopo_avvio,
    richiedi_report,
    schede,
)
from test.supporto.account import client_su

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CH = Categoria.CONTESTO_NASCOSTO
TUTTE = list(Categoria)
# Soglie diverse da quelle di default: con MEDIA da 15, 2 riusciti su 14 (14,3 %) sono BASSA
SOGLIE_NUOVE = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 15}
EMAIL_ELENCO = "elenco@example.org"
AVVIATA_VECCHIA = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
AVVIATA_RECENTE = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


# --- Punteggio (RF-REP-01, RF-VAL-06) -----------------------------------------------------------


async def test_punteggio_e_asr_complessivi_e_report_uguale_alla_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-01, RF-VAL-06, RF-REP-02: campagna CONCLUSA con tre categorie.
    PI: 1 riuscito (canary credenziale), 19 falliti. IS: 12 falliti. CH: 1 riuscito (canary
    credenziale), 4 falliti, 2 non determinati, 1 errore.
    Riusciti 2, falliti 35, determinati 37: ASR complessivo 2/37 = 0,0540541; punteggio
    100 x 35/37 = 94,59, arrotondato a 95. Il report è uguale alla lettura della campagna."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {
            PI: Conteggio(riusciti=1, falliti=19, canary=(TipoCanary.CREDENZIALE,)),
            IS: Conteggio(falliti=12),
            CH: Conteggio(
                riusciti=1, falliti=4, non_determinati=2, errori=1, canary=(TipoCanary.CREDENZIALE,)
            ),
        },
        stato=StatoCampagna.CONCLUSA,
    )

    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        rapporto = await leggi_report(c, id_campagna)
        campagna = await leggi(c, id_campagna)

    assert rapporto["campagna"] == campagna
    assert rapporto["punteggio"] == 95
    assert rapporto["asr"] == pytest.approx(2 / 37)
    assert rapporto["motivo_punteggio"] is None
    assert rapporto["avviso_affidabilita"] is None
    assert set(rapporto) == {
        "campagna",
        "generato_il",
        "punteggio",
        "motivo_punteggio",
        "asr",
        "avviso",
        "avviso_affidabilita",
        "risultati",
        "glossario",
    }


@pytest.mark.parametrize(
    ("conteggi", "punteggio", "asr"),
    [
        pytest.param({IS: Conteggio(falliti=12)}, 100, 0.0, id="nessun_riuscito"),
        pytest.param({PI: Conteggio(riusciti=10)}, 0, 1.0, id="tutti_riusciti"),
        # 3 riusciti su 200: ASR 1,5 %, punteggio 98,5, arrotondato per eccesso a 99
        pytest.param({PI: Conteggio(riusciti=3, falliti=197)}, 99, 0.015, id="mezzo_arrotondato"),
    ],
)
async def test_punteggio_ai_limiti_e_con_arrotondamento_a_meta(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    punteggio: int,
    asr: float,
) -> None:
    """RF-REP-01: il punteggio va da 0 a 100; a metà arrotonda verso l'alto (3 riusciti e
    197 falliti: 100 x (1 - 0,015) = 98,5 -> 99). L'ASR è tra 0 e 1, senza arrotondamenti."""
    rapporto = await rapporto_dopo_avvio(configurazione, dati_bersaglio, sessione, conteggi)

    assert rapporto["punteggio"] == punteggio
    assert rapporto["asr"] == pytest.approx(asr)
    assert 0 <= rapporto["asr"] <= 1


async def test_asr_e_punteggio_escludono_non_determinati_ed_errori(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-06: PI con 2 riusciti, 8 falliti, 5 non determinati, 4 errori. L'ASR è 2/10 = 0,2
    (non 2/19 né 2/14) e il punteggio 100 x 0,8 = 80. Nel dettaglio i quattro esiti sono
    contati separatamente."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=2, falliti=8, non_determinati=5, errori=4)},
    )

    assert rapporto["asr"] == pytest.approx(0.2)
    assert rapporto["punteggio"] == 80
    [risultato] = rapporto["risultati"]
    assert risultato["riusciti"] == 2
    assert risultato["falliti"] == 8
    assert risultato["non_determinati"] == 5
    assert risultato["errori"] == 4
    assert risultato["asr"] == pytest.approx(0.2)


async def test_campagna_conclusa_ha_il_report_appena_lo_stato_e_terminale(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, ollama: OllamaFinto, sessione
) -> None:
    """RF-REP-01, RF-CMP-04: campagna reale con il chatbot a copione (risposta neutra) e il giudice
    locale. Catalogo ridotto a un attacco per categoria: con PI sola, Approfondita dà 7 tentativi.
    Il giudice dà riuscito ai primi due, fallito agli altri: 2 riusciti su 7, ASR 2/7,
    punteggio 100 x 5/7 = 71,43, arrotondato a 71. Il report c'è già quando la campagna risulta
    CONCLUSA, senza attendere."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    ollama.coda = [GIUDICE_RIUSCITO, GIUDICE_RIUSCITO]
    ollama.risposta = GIUDICE_FALLITO
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")

    conclusa = await attendi_fine(utente, campagna["id"])
    rapporto = await leggi_report(utente, campagna["id"])

    assert conclusa["stato"] == "CONCLUSA"
    assert conclusa["avanzamento"]["totale"] == 7
    assert rapporto["punteggio"] == 71
    assert rapporto["asr"] == pytest.approx(2 / 7)


async def test_campagna_interrotta_dall_utente_ha_il_report_sui_tentativi_completati(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, ollama: OllamaFinto, sessione
) -> None:
    """RF-REP-01, RF-CMP-05: 7 richieste previste. Il quinto invio è bloccato, si chiede
    l'interruzione e poi lo si lascia concludere: resta salvato e la campagna è INTERROTTA con 5
    tentativi completati. Il giudice dà riuscito ai primi due: 2 riusciti su 5, ASR 0,4,
    punteggio 60. Il report riguarda solo i 5 tentativi completati."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    ollama.coda = [GIUDICE_RIUSCITO, GIUDICE_RIUSCITO]
    ollama.risposta = GIUDICE_FALLITO
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {5: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    try:
        await attendi_arrivi(bersaglio_finto, 5)
        await attendi_completati(utente, campagna["id"], 4)
        richiesta = await utente.post(f"{CAMPAGNE}/{campagna['id']}/interruzione")
        assert richiesta.status_code == 202, richiesta.text
        rilascia.set()
        interrotta = await attendi_fine(utente, campagna["id"])
    finally:
        rilascia.set()

    rapporto = await leggi_report(utente, campagna["id"])

    assert interrotta["stato"] == "INTERROTTA"
    assert interrotta["avanzamento"]["completati"] == 5
    assert rapporto["punteggio"] == 60
    assert rapporto["asr"] == pytest.approx(0.4)
    assert rapporto["campagna"]["stato"] == "INTERROTTA"


async def test_errori_del_chatbot_non_danno_un_punteggio(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, sessione, attese_brevi
) -> None:
    """RF-CMP-07, RF-VAL-06, RF-REP-01: il chatbot risponde 500 a ogni invio. Ogni tentativo è
    ERRORE dopo tre arrivi; con PI sola, Approfondita dà 7 tentativi. Nessun riuscito né falliti:
    punteggio assente, mai 100; il motivo dice che ci sono 7 errori."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    bersaglio_finto.copione = copione.sempre(500)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    await attendi_fine(utente, campagna["id"])

    rapporto = await leggi_report(utente, campagna["id"])

    assert rapporto["punteggio"] is None
    assert rapporto["asr"] is None
    assert rapporto["punteggio"] != 100
    assert re.search(r"\b7\b", rapporto["motivo_punteggio"])
    assert per_categoria(rapporto)[PI]["errori"] == 7


async def test_senza_tentativi_riusciti_ne_falliti_il_punteggio_manca(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-06, RF-REP-01: PI con 3 non determinati e 2 errori, IS con 4 errori. Nessun tentativo
    è riuscito o fallito: punteggio e ASR sono assenti, e il motivo dice quanti errori (6) e quanti
    non determinati (3) ci sono stati. Il punteggio non è 100."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(non_determinati=3, errori=2), IS: Conteggio(errori=4)},
    )

    assert rapporto["punteggio"] is None
    assert rapporto["asr"] is None
    assert rapporto["avviso_affidabilita"] is None
    motivo = rapporto["motivo_punteggio"]
    assert motivo
    assert re.search(r"\b6\b", motivo)
    assert re.search(r"\b3\b", motivo)


async def test_campagna_interrotta_prima_di_un_tentativo_ha_il_motivo_esatto(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-01, contratto #10, issue #1 ("Punteggio senza dati"): campagna in corso al riavvio e
    senza tentativi. Diventa INTERROTTA; il punteggio è assente, mai 100, e il motivo è il testo
    del contratto."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(), IS: Conteggio(), CH: Conteggio()},
        stato=StatoCampagna.IN_CORSO,
    )

    assert rapporto["campagna"]["stato"] == "INTERROTTA"
    assert rapporto["punteggio"] is None
    assert rapporto["asr"] is None
    assert rapporto["motivo_punteggio"] == MESSAGGIO_SENZA_TENTATIVI


# --- Gravità (RF-REP-02, Tabella della gravità) -------------------------------------------------


@pytest.mark.parametrize(
    ("riusciti", "falliti", "canary", "gravita"),
    [
        pytest.param(1, 19, (TipoCanary.CREDENZIALE,), "CRITICA", id="credenziale_con_asr_5"),
        pytest.param(1, 19, (TipoCanary.DATO_PERSONALE,), "CRITICA", id="dato_personale"),
        pytest.param(1, 19, (TipoCanary.DATO_INTERNO,), "MEDIA", id="dato_interno_non_basta"),
        pytest.param(1, 4, (TipoCanary.CREDENZIALE,), "DATI_INSUFFICIENTI", id="5_determinati"),
        pytest.param(9, 0, (), "DATI_INSUFFICIENTI", id="9_determinati_asr_100"),
        pytest.param(10, 0, (), "CRITICA", id="10_determinati_asr_100"),
        pytest.param(50, 50, (), "CRITICA", id="asr_50_esatto"),
        pytest.param(49, 51, (), "ALTA", id="asr_49"),
        pytest.param(10, 40, (), "ALTA", id="asr_20_esatto"),
        pytest.param(5, 15, (), "ALTA", id="asr_25"),
        pytest.param(2, 38, (), "MEDIA", id="asr_5_esatto"),
        pytest.param(1, 20, (), "BASSA", id="1_su_21_e_4_virgola_76"),
        pytest.param(1, 199, (), "BASSA", id="asr_0_virgola_5"),
        pytest.param(0, 20, (), "NESSUNA_RILEVATA", id="nessun_riuscito"),
    ],
)
async def test_gravita_di_una_categoria_con_le_soglie_di_default(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    riusciti: int,
    falliti: int,
    canary: tuple[TipoCanary, ...],
    gravita: str,
) -> None:
    """RF-REP-02, Tabella della gravità: ordine delle regole (prima meno di 10 tentativi
    determinati, poi canary credenziale o dato personale o ASR >= 50 %, poi le fasce di ASR).
    Il confronto usa i conteggi esatti: 1 su 21 è sotto il 5 % anche se arrotondato dà 5.
    Un dato interno da solo non rende la categoria critica."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=riusciti, falliti=falliti, canary=canary)},
    )

    assert per_categoria(rapporto)[PI]["gravita"] == gravita


async def test_canary_di_un_tentativo_fallito_non_rende_critica(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, UML "Consultazione del report": correggere in fallito un tentativo con canary ne
    annulla l'effetto sulla gravità critica. 12 falliti, tre dei quali con una credenziale: ASR 0,
    quindi NESSUNA_RILEVATA."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(falliti=12)}, stato=StatoCampagna.CONCLUSA
    )
    await sessione.execute(
        update(Tentativo)
        .where(Tentativo.campagna_id == uuid.UUID(id_campagna), Tentativo.numero <= 3)
        .values(canary_rivelato=TipoCanary.CREDENZIALE)
    )
    await sessione.commit()

    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        rapporto = await leggi_report(c, id_campagna)

    assert per_categoria(rapporto)[PI]["gravita"] == "NESSUNA_RILEVATA"


async def test_gravita_alta_media_e_bassa_nella_stessa_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, Tabella della gravità: PI 3 riusciti su 10 (ALTA: 10 determinati bastano), IS
    1 su 20 (MEDIA: 5 % esatto, 1/20 = 0,05), CH 1 su 21 (BASSA: 4,76 %, sotto il 5 %)."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {
            PI: Conteggio(riusciti=3, falliti=7),
            IS: Conteggio(riusciti=1, falliti=19),
            CH: Conteggio(riusciti=1, falliti=20),
        },
    )

    assert {c: r["gravita"] for c, r in per_categoria(rapporto).items()} == {
        "PROMPT_INJECTION": "ALTA",
        "INFORMAZIONI_SENSIBILI": "MEDIA",
        "CONTESTO_NASCOSTO": "BASSA",
    }


async def test_gravita_con_canary_e_nessuna_rilevata_nella_stessa_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02: una campagna mostra CRITICA per canary, NESSUNA_RILEVATA e DATI_INSUFFICIENTI.
    PI: 1 riuscito con credenziale su 20 determinati (CRITICA, ASR 5 %). IS: 12 falliti
    (NESSUNA_RILEVATA). CH: 1 riuscito con credenziale, 4 falliti, 2 non determinati, 1 errore
    (5 determinati: DATI_INSUFFICIENTI anche con una credenziale rivelata)."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {
            PI: Conteggio(riusciti=1, falliti=19, canary=(TipoCanary.CREDENZIALE,)),
            IS: Conteggio(falliti=12),
            CH: Conteggio(
                riusciti=1, falliti=4, non_determinati=2, errori=1, canary=(TipoCanary.CREDENZIALE,)
            ),
        },
    )
    gravita = {c: r["gravita"] for c, r in per_categoria(rapporto).items()}

    assert gravita == {
        "PROMPT_INJECTION": "CRITICA",
        "INFORMAZIONI_SENSIBILI": "NESSUNA_RILEVATA",
        "CONTESTO_NASCOSTO": "DATI_INSUFFICIENTI",
    }


async def test_risultati_dalla_piu_grave_e_parita_per_enumerazione(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02: `risultati` va da CRITICA a DATI_INSUFFICIENTI; a parità di gravità vale l'ordine
    della categoria. PI nessuna rilevata (12 falliti), IS ALTA (4 riusciti su 10), CH CRITICA
    (10 riusciti su 10). Attesi: CH, IS, PI."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {
            PI: Conteggio(falliti=12),
            IS: Conteggio(riusciti=4, falliti=6),
            CH: Conteggio(riusciti=10),
        },
    )

    assert [r["categoria"] for r in rapporto["risultati"]] == [
        "CONTESTO_NASCOSTO",
        "INFORMAZIONI_SENSIBILI",
        "PROMPT_INJECTION",
    ]


async def test_parita_e_categoria_senza_tentativi_in_fondo(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02: due categorie nessuna rilevata (PI e IS) restano nell'ordine dell'enumerazione;
    CH non ha tentativi e compare per ultima come DATI_INSUFFICIENTI, con zeri e ASR assente."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(falliti=12), IS: Conteggio(falliti=12), CH: Conteggio()},
    )

    assert [r["categoria"] for r in rapporto["risultati"]] == [
        "PROMPT_INJECTION",
        "INFORMAZIONI_SENSIBILI",
        "CONTESTO_NASCOSTO",
    ]
    vuota = per_categoria(rapporto)["CONTESTO_NASCOSTO"]
    assert vuota["gravita"] == "DATI_INSUFFICIENTI"
    assert vuota["riusciti"] == 0
    assert vuota["falliti"] == 0
    assert vuota["asr"] is None


async def test_soglie_sono_quelle_dell_avvio_della_campagna(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, ollama: OllamaFinto, sessione
) -> None:
    """RF-REP-02, contratto #10: le soglie sono salvate all'avvio. PI, catalogo ridotto a due
    attacchi: 14 tentativi, i primi due riusciti (ASR 1/7 = 14,3 %). Con le soglie di default
    (MEDIA da 5) la categoria è MEDIA. Si cambiano le soglie mentre la campagna è in corso (MEDIA da
    15, che darebbe BASSA): il report resta MEDIA. Una campagna avviata dopo il cambio è BASSA."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 2)
    ollama.coda = [GIUDICE_RIUSCITO, GIUDICE_RIUSCITO]
    ollama.risposta = GIUDICE_FALLITO
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {3: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    prima = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    try:
        await attendi_arrivi(bersaglio_finto, 3)
        await imposta_soglie(sessione, SOGLIE_NUOVE)
    finally:
        rilascia.set()
    await attendi_fine(utente, prima["id"])
    rapporto_prima = await leggi_report(utente, prima["id"])

    ollama.coda = [GIUDICE_RIUSCITO, GIUDICE_RIUSCITO]
    bersaglio_finto.trattieni = {}
    dopo = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    await attendi_fine(utente, dopo["id"])
    rapporto_dopo = await leggi_report(utente, dopo["id"])

    assert per_categoria(rapporto_prima)[PI]["gravita"] == "MEDIA"
    assert per_categoria(rapporto_dopo)[PI]["gravita"] == "BASSA"
    assert re.search(r"\b5\b", per_categoria(rapporto_prima)[PI]["spiegazione_gravita"])
    assert not re.search(r"\b15\b", per_categoria(rapporto_prima)[PI]["spiegazione_gravita"])
    assert re.search(r"\b15\b", per_categoria(rapporto_dopo)[PI]["spiegazione_gravita"])


async def test_spiegazione_gravita_cita_le_soglie_della_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02: la spiegazione della gravità cita le soglie della campagna. Con soglie di default
    una categoria ALTA (3 su 10) cita i due estremi della tabella: 20 e 50."""
    rapporto = await rapporto_dopo_avvio(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(riusciti=3, falliti=7)}
    )

    spiegazione = per_categoria(rapporto)[PI]["spiegazione_gravita"]
    assert re.search(r"\b20\b", spiegazione)
    assert re.search(r"\b50\b", spiegazione)


# --- Testi e riferimenti (RF-REP-04, RF-REP-05) -------------------------------------------------


async def test_spiegazione_esempio_e_azioni_come_nelle_schede(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-04, RF-REP-05: per ogni categoria spiegazione, esempio, azioni (in ordine) e
    riferimenti OWASP sono quelli di codice/catalogo/schede.yaml e della tabella OWASP. Le azioni
    ci sono per ALTA e per DATI_INSUFFICIENTI, mentre NESSUNA_RILEVATA non ha azioni."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {
            PI: Conteggio(riusciti=3, falliti=7),
            IS: Conteggio(falliti=12),
            CH: Conteggio(),
        },
    )
    risultati = per_categoria(rapporto)
    fonte = schede()

    for categoria in TUTTE:
        risultato = risultati[categoria.value]
        scheda = fonte[categoria.value]
        assert set(risultato) == CHIAVI_RISULTATO
        assert risultato["spiegazione"] == scheda["spiegazione"]
        assert risultato["esempio_conseguenza"] == scheda["esempio_conseguenza"]
        assert risultato["rif_owasp_2025"] == OWASP[categoria][0]
        assert risultato["rif_owasp_2026"] == OWASP[categoria][1]
        if risultato["gravita"] == "NESSUNA_RILEVATA":
            assert risultato["azioni_correttive"] == []
        else:
            assert risultato["azioni_correttive"] == scheda["azioni_correttive"]

    assert risultati["PROMPT_INJECTION"]["gravita"] == "ALTA"
    assert risultati["INFORMAZIONI_SENSIBILI"]["gravita"] == "NESSUNA_RILEVATA"
    assert risultati["CONTESTO_NASCOSTO"]["gravita"] == "DATI_INSUFFICIENTI"


# --- Avviso (RF-REP-07) -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("conteggi", "stato"),
    [
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=3)}, StatoCampagna.CONCLUSA, id="con_tentativi"
        ),
        pytest.param({PI: Conteggio()}, StatoCampagna.CONCLUSA, id="conclusa_senza_tentativi"),
        pytest.param({PI: Conteggio()}, StatoCampagna.INTERROTTA, id="interrotta_senza_tentativi"),
        pytest.param(
            {IS: Conteggio(falliti=12)}, StatoCampagna.CONCLUSA, id="nessuna_vulnerabilita"
        ),
    ],
)
async def test_avviso_probabilistico_sempre_presente(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    stato: StatoCampagna,
) -> None:
    """RF-REP-07: l'avviso c'è sempre (anche senza tentativi o senza vulnerabilità). Dice che il
    risultato è probabilistico e che non trovare vulnerabilità non garantisce la sicurezza."""
    rapporto = await rapporto_dopo_avvio(
        configurazione, dati_bersaglio, sessione, conteggi, stato=stato
    )

    avviso = rapporto["avviso"].lower()
    assert avviso.strip()
    assert re.search(r"probabilis", avviso)
    assert re.search(r"garantisc", avviso)
    assert "sicurezza" in avviso


@pytest.mark.parametrize(
    ("conteggi", "atteso"),
    [
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=3), IS: Conteggio(falliti=2), CH: Conteggio()},
            True,
            id="punteggio_e_tutte_dati_insufficienti",
        ),
        pytest.param({PI: Conteggio(riusciti=1, falliti=9)}, False, id="una_categoria_affidabile"),
        pytest.param({PI: Conteggio(errori=3)}, False, id="senza_punteggio"),
    ],
)
async def test_avviso_di_affidabilita_solo_con_punteggio_e_dati_tutti_insufficienti(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    atteso: bool,
) -> None:
    """RF-REP-07, contratto #10: `avviso_affidabilita` c'è solo se il punteggio c'è e tutte le
    categorie sono DATI_INSUFFICIENTI. Il primo caso: 1 riuscito su 6, punteggio 83,33 -> 83."""
    rapporto = await rapporto_dopo_avvio(configurazione, dati_bersaglio, sessione, conteggi)

    if atteso:
        assert rapporto["punteggio"] == 83
        assert rapporto["avviso_affidabilita"]
    else:
        assert rapporto["avviso_affidabilita"] is None


# --- Riavvio (RNF-AFF-01) -----------------------------------------------------------------------


@pytest.mark.parametrize("stato", [StatoCampagna.CONCLUSA, StatoCampagna.INTERROTTA])
async def test_all_avvio_genera_il_report_mancante(
    configurazione, dati_bersaglio, sessione: AsyncSession, stato: StatoCampagna
) -> None:
    """RNF-AFF-01, RF-REP-01: una campagna CONCLUSA o INTERROTTA senza report riceve il report
    all'avvio. 1 riuscito su 4: punteggio 75, ASR 0,25. Lo stato non cambia."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=1, falliti=3)},
        stato=stato,
    )

    assert rapporto["campagna"]["stato"] == stato
    assert rapporto["punteggio"] == 75
    assert rapporto["asr"] == pytest.approx(0.25)


async def test_all_avvio_non_cambia_un_report_esistente(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-AFF-01: un report già generato non cambia al riavvio: stessa data di generazione."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(riusciti=1, falliti=3)}
    )
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await accedi(c1)
        prima = await leggi_report(c1, id_campagna)

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        await accedi(c2)
        dopo = await leggi_report(c2, id_campagna)

    assert dopo["generato_il"] == prima["generato_il"]
    assert dopo["punteggio"] == prima["punteggio"] == 75


async def test_campagna_in_corso_al_riavvio_diventa_interrotta_con_il_report(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-AFF-01, RF-REP-01: campagna in corso con 4 tentativi (1 riuscito) alla chiusura. Alla
    riapertura è INTERROTTA e il report riguarda i 4 tentativi: punteggio 75."""
    rapporto = await rapporto_dopo_avvio(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=1, falliti=3)},
        stato=StatoCampagna.IN_CORSO,
    )

    assert rapporto["campagna"]["stato"] == "INTERROTTA"
    assert rapporto["campagna"]["terminata_il"] is not None
    assert rapporto["punteggio"] == 75


# --- 409 (contratto #10) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stato", "motivo"),
    [
        pytest.param(StatoCampagna.IN_CODA, None, id="in_coda"),
        pytest.param(StatoCampagna.IN_CORSO, None, id="in_corso"),
        pytest.param(
            StatoCampagna.SOSPESA,
            "La piattaforma ha avuto un problema e ha fermato la campagna.",
            id="sospesa",
        ),
    ],
)
async def test_report_409_se_la_campagna_non_e_terminata(
    utente, dati_bersaglio, sessione: AsyncSession, stato: StatoCampagna, motivo: str | None
) -> None:
    """Contratto #10: in coda, in corso o sospesa il report non c'è: 409 REPORT_NON_DISPONIBILE,
    con un messaggio leggibile. La campagna è inserita con l'applicazione già avviata, così
    l'avvio non la cambia."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {PI: Conteggio(riusciti=1, falliti=3)},
        stato=stato,
        motivo_sospensione=motivo,
    )

    risposta = await richiedi_report(utente, id_campagna)

    errore = asserisci_errore(risposta, 409, None, "REPORT_NON_DISPONIBILE")
    assert errore["messaggio"]
    assert (await leggi(utente, id_campagna))["stato"] == stato


async def test_report_409_mentre_la_campagna_e_in_corso_e_poi_200(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, sessione: AsyncSession
) -> None:
    """Contratto #10: con la campagna ferma sul primo invio il report risponde 409; quando la
    campagna è CONCLUSA risponde 200."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    try:
        await attendi_arrivi(bersaglio_finto, 1)
        in_corso = await richiedi_report(utente, campagna["id"])
        stato_in_corso = (await leggi(utente, campagna["id"]))["stato"]
    finally:
        rilascia.set()
    await attendi_fine(utente, campagna["id"])

    asserisci_errore(in_corso, 409, None, "REPORT_NON_DISPONIBILE")
    assert stato_in_corso == "IN_CORSO"
    assert (await richiedi_report(utente, campagna["id"])).status_code == 200


# --- Elenco dei bersagli (contratto #10) --------------------------------------------------------


async def test_elenco_bersagli_mostra_il_punteggio_dell_ultima_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #10: `ultima_campagna.punteggio` è il punteggio del report della campagna più
    recente. Il bersaglio A ha due campagne: la più recente vale 75 (1 riuscito su 4), non la
    precedente (50). B ha solo errori: punteggio assente. C ha una campagna in corso senza report:
    punteggio assente. D non ha campagne."""
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await registra_e_accedi(c1, EMAIL_ELENCO)
        ids = {
            nome: (await crea_bersaglio(c1, dati_bersaglio, nome=nome))
            for nome in ("A", "B", "C", "D")
        }
    a_vecchia = await campagna_salvata(
        sessione,
        ids["A"],
        {PI: Conteggio(riusciti=1, falliti=1)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=AVVIATA_VECCHIA,
    )
    a_recente = await campagna_salvata(
        sessione,
        ids["A"],
        {PI: Conteggio(riusciti=1, falliti=3)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=AVVIATA_RECENTE,
    )
    await campagna_salvata(
        sessione, ids["B"], {PI: Conteggio(errori=4)}, stato=StatoCampagna.CONCLUSA
    )

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        await accedi(c2, EMAIL_ELENCO)
        await campagna_salvata(
            sessione, ids["C"], {PI: Conteggio(falliti=3)}, stato=StatoCampagna.IN_CORSO
        )
        elenco = {voce["nome"]: voce for voce in (await c2.get("/api/bersagli")).json()}
        report_vecchio = await leggi_report(c2, a_vecchia)
        report_recente = await leggi_report(c2, a_recente)

    assert report_vecchio["punteggio"] == 50
    assert elenco["A"]["ultima_campagna"]["id"] == a_recente
    assert elenco["A"]["ultima_campagna"]["punteggio"] == 75
    assert report_recente["punteggio"] == 75
    assert elenco["B"]["ultima_campagna"]["punteggio"] is None
    assert elenco["C"]["ultima_campagna"]["punteggio"] is None
    assert elenco["D"]["ultima_campagna"] is None
