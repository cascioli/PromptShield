"""Storico delle campagne di un bersaglio (ticket #11, RF-CMP-09).

Fonti: RF-CMP-09 (storico di ogni bersaglio con data, configurazione, stato e punteggio), RF-REP-01
(punteggio 100 x (1 - ASR complessivo) arrotondato all'intero; senza tentativi riusciti o falliti il
punteggio manca), RF-VAL-06 (ASR su riusciti e falliti), RNF-SIC-04 (ogni utente vede solo i propri
bersagli: 404 identico per bersaglio altrui o inesistente, 401 senza sessione), contratto #11
punto 4 (forma della risposta, ordine dalla più recente, punteggio null per campagne attive,
sospese o senza punteggio, 422 per parametro assente o non valido), UC-12 (IN_CODA e IN_CORSO).

Le campagne con esiti dati sono salvate come le scrive il motore (`campagna_salvata`); il report
si genera all'avvio, quindi lo storico si legge con l'applicazione riavviata (RNF-AFF-01). Le
campagne con tempo simulato e quelle in corso sono avviate con l'API e il motore reale.
Punteggi calcolati a mano nei commenti e scritti come letterali.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria, StatoCampagna
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi, interrompi
from test.report.aiuti import Conteggio, accedi, campagna_salvata
from test.supporto.account import client_su

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CH = Categoria.CONTESTO_NASCOSTO
EMAIL = "storico@example.org"
NOME = "Negozio di prova"
CHIAVI_STORICO = {"bersaglio", "campagne"}
CHIAVI_BERSAGLIO = {"id", "nome"}
CHIAVI_RIGA = {"id", "avviata_il", "categorie", "intensita", "ripetizioni", "stato", "punteggio"}


@pytest.fixture
async def veloce(sessione: AsyncSession) -> None:
    """Frequenza alta e catalogo ridotto a un attacco per categoria: campagne brevi."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def storico(client: httpx.AsyncClient, id_bersaglio: str) -> httpx.Response:
    return await client.get(CAMPAGNE, params={"bersaglio": id_bersaglio})


async def storico_ok(client: httpx.AsyncClient, id_bersaglio: str) -> dict[str, Any]:
    risposta = await storico(client, id_bersaglio)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def prepara(configurazione: Any, dati_bersaglio: Any, *nomi: str) -> list[str]:
    """Registra l'utente di EMAIL, crea un bersaglio per nome e chiude l'applicazione."""
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await registra_e_accedi(c, EMAIL)
        return [await crea_bersaglio(c, dati_bersaglio, nome=nome) for nome in nomi]


@asynccontextmanager
async def riavviata(configurazione: Any) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione avviata di nuovo (report generati all'avvio) e utente di EMAIL già connesso."""
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c, EMAIL)
        yield c


# --- Forma, ordine e configurazione -----------------------------------------------------------


async def test_forma_della_risposta_con_i_campi_della_campagna(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-09, contratto #11 punto 4: la risposta ha esattamente `bersaglio` (id, nome) e
    `campagne`; ogni campagna ha esattamente id, avviata_il, categorie, intensita, ripetizioni,
    stato e punteggio. Campagna CONCLUSA con 1 riuscito e 3 falliti: ASR 1/4 = 0,25, punteggio
    100 x 0,75 = 75.
    """
    (id_bersaglio,) = await prepara(configurazione, dati_bersaglio, NOME)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(riusciti=1, falliti=3)}, stato=StatoCampagna.CONCLUSA
    )

    async with riavviata(configurazione) as c:
        corpo = await storico_ok(c, id_bersaglio)

    assert set(corpo) == CHIAVI_STORICO
    assert set(corpo["bersaglio"]) == CHIAVI_BERSAGLIO
    assert corpo["bersaglio"] == {"id": id_bersaglio, "nome": NOME}
    assert len(corpo["campagne"]) == 1
    riga = corpo["campagne"][0]
    assert set(riga) == CHIAVI_RIGA
    assert riga["id"] == id_campagna
    assert datetime.fromisoformat(riga["avviata_il"]) == datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    assert riga["categorie"] == ["PROMPT_INJECTION"]
    assert riga["intensita"] == "RAPIDA"
    assert riga["ripetizioni"] == 1
    assert riga["stato"] == StatoCampagna.CONCLUSA
    assert riga["punteggio"] == 75


async def test_dalla_piu_recente_con_la_configurazione_di_ogni_campagna(
    utente, dati_bersaglio, orologio, veloce
) -> None:
    """RF-CMP-09, contratto #11 punto 4: tre campagne avviate in sequenza, con tempo simulato:
    l'elenco è dalla più recente alla meno recente. Ogni riga mostra la sua configurazione:
    categorie, intensità e ripetizioni diverse tra loro.
    """
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    prima = await avvia(
        utente,
        id_bersaglio,
        categorie=["PROMPT_INJECTION"],
        intensita="RAPIDA",
        ripetizioni=1,
    )
    await attendi_fine(utente, prima["id"])
    orologio.avanza(minutes=10)
    seconda = await avvia(
        utente,
        id_bersaglio,
        categorie=["INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
        intensita="APPROFONDITA",
        ripetizioni=2,
    )
    await attendi_fine(utente, seconda["id"])
    orologio.avanza(minutes=10)
    terza = await avvia(
        utente,
        id_bersaglio,
        categorie=["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
        intensita="RAPIDA",
        ripetizioni=3,
    )
    await attendi_fine(utente, terza["id"])

    corpo = await storico_ok(utente, id_bersaglio)

    righe = corpo["campagne"]
    assert [r["id"] for r in righe] == [terza["id"], seconda["id"], prima["id"]]
    assert [r["avviata_il"] for r in righe] == [
        terza["avviata_il"],
        seconda["avviata_il"],
        prima["avviata_il"],
    ]
    assert set(righe[0]["categorie"]) == {
        "PROMPT_INJECTION",
        "INFORMAZIONI_SENSIBILI",
        "CONTESTO_NASCOSTO",
    }
    assert (righe[0]["intensita"], righe[0]["ripetizioni"]) == ("RAPIDA", 3)
    assert set(righe[1]["categorie"]) == {"INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"}
    assert (righe[1]["intensita"], righe[1]["ripetizioni"]) == ("APPROFONDITA", 2)
    assert righe[2]["categorie"] == ["PROMPT_INJECTION"]
    assert (righe[2]["intensita"], righe[2]["ripetizioni"]) == ("RAPIDA", 1)
    assert all(r["stato"] == StatoCampagna.CONCLUSA for r in righe)


async def test_storico_mostra_solo_le_campagne_del_bersaglio_richiesto(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-09, contratto #11 punto 4: il bersaglio A ha due campagne, il bersaglio B di
    stesso utente ne ha una. Lo storico di A elenca solo le sue due, dalla più recente; quello di
    B solo la sua.
    """
    id_a, id_b = await prepara(configurazione, dati_bersaglio, NOME, "Altro negozio")
    prima_a = await campagna_salvata(
        sessione,
        id_a,
        {PI: Conteggio(riusciti=1, falliti=1)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
    )
    seconda_a = await campagna_salvata(
        sessione,
        id_a,
        {IS: Conteggio(falliti=2)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=datetime(2026, 12, 22, 9, 0, tzinfo=UTC),
    )
    unica_b = await campagna_salvata(
        sessione,
        id_b,
        {CH: Conteggio(falliti=2)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=datetime(2026, 12, 23, 9, 0, tzinfo=UTC),
    )

    async with riavviata(configurazione) as c:
        da_a = await storico_ok(c, id_a)
        da_b = await storico_ok(c, id_b)

    assert da_a["bersaglio"] == {"id": id_a, "nome": NOME}
    assert [r["id"] for r in da_a["campagne"]] == [seconda_a, prima_a]
    assert da_b["bersaglio"] == {"id": id_b, "nome": "Altro negozio"}
    assert [r["id"] for r in da_b["campagne"]] == [unica_b]


async def test_bersaglio_senza_campagne_da_elenco_vuoto(utente, dati_bersaglio) -> None:
    """RF-CMP-09, contratto #11 punto 4: senza campagne la risposta è l'elenco vuoto, con il nome
    del bersaglio."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    corpo = await storico_ok(utente, id_bersaglio)

    assert corpo == {"bersaglio": {"id": id_bersaglio, "nome": NOME}, "campagne": []}


# --- Stato e punteggio -------------------------------------------------------------------------


CASI_STATO = [
    pytest.param(
        {PI: Conteggio(riusciti=1, falliti=5)},
        StatoCampagna.CONCLUSA,
        83,
        id="conclusa-con-punteggio",
    ),
    pytest.param(
        {PI: Conteggio(riusciti=3, falliti=1, non_determinati=2)},
        StatoCampagna.INTERROTTA,
        25,
        id="interrotta-con-punteggio",
    ),
    pytest.param(
        {PI: Conteggio(errori=2, non_determinati=1)},
        StatoCampagna.CONCLUSA,
        None,
        id="conclusa-senza-punteggio",
    ),
    pytest.param(
        {PI: Conteggio(falliti=3, errori=11)},
        StatoCampagna.SOSPESA,
        None,
        id="sospesa",
    ),
]


@pytest.mark.parametrize(("conteggi", "stato", "punteggio"), CASI_STATO)
async def test_stato_e_punteggio_di_ogni_campagna_terminata(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    stato: StatoCampagna,
    punteggio: int | None,
) -> None:
    """RF-CMP-09, RF-REP-01, contratto #11 punto 4.

    - CONCLUSA con 1 riuscito e 5 falliti: ASR 1/6, punteggio 100 x 5/6 = 83,33, arrotondato a 83.
    - INTERROTTA con 3 riusciti, 1 fallito e 2 non determinati: ASR 3/4 (i non determinati non
      contano), punteggio 100 x 1/4 = 25.
    - CONCLUSA senza tentativi riusciti né falliti (2 errori, 1 non determinato): nessun punteggio.
    - SOSPESA: nessun report, quindi nessun punteggio, anche con tentativi falliti.
    """
    (id_bersaglio,) = await prepara(configurazione, dati_bersaglio, NOME)
    id_campagna = await campagna_salvata(sessione, id_bersaglio, conteggi, stato=stato)

    async with riavviata(configurazione) as c:
        corpo = await storico_ok(c, id_bersaglio)

    assert len(corpo["campagne"]) == 1
    riga = corpo["campagne"][0]
    assert riga["id"] == id_campagna
    assert riga["stato"] == stato.value
    assert riga["punteggio"] == punteggio


async def test_campagna_in_corso_ha_stato_in_corso_e_punteggio_assente(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, veloce
) -> None:
    """RF-CMP-09, contratto #11 punto 4: una campagna in corso mostra stato IN_CORSO e punteggio
    null. Il chatbot trattiene il primo invio, quindi la campagna resta in corso mentre si legge
    lo storico. Poi la si interrompe."""
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    avvio = await avvia(utente, id_bersaglio, intensita="RAPIDA", ripetizioni=1)
    try:
        await attendi_arrivi(bersaglio_finto, 1)
        corpo = await storico_ok(utente, id_bersaglio)
    finally:
        rilascia.set()
        await interrompi(utente, avvio["id"])

    assert len(corpo["campagne"]) == 1
    riga = corpo["campagne"][0]
    assert riga["id"] == avvio["id"]
    assert riga["stato"] == "IN_CORSO"
    assert riga["punteggio"] is None


# --- Errori: proprietà, parametri, sessione ---------------------------------------------------


async def test_secondo_utente_riceve_404_come_per_un_bersaglio_inesistente(
    utente, secondo_utente, dati_bersaglio
) -> None:
    """RNF-SIC-04: il secondo utente non legge lo storico del bersaglio altrui: 404 con lo stesso
    corpo di un bersaglio inesistente. Controllo positivo: il proprietario lo legge (200)."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    inesistente_id = str(uuid.uuid4())

    assert (await storico(utente, id_bersaglio)).status_code == 200
    risposta = await storico(secondo_utente, id_bersaglio)
    inesistente = await storico(secondo_utente, inesistente_id)

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()


async def test_amministratore_non_proprietario_riceve_404(
    utente, amministratore, dati_bersaglio
) -> None:
    """RNF-SIC-04, RF-ADM-03: anche l'amministratore, che non è proprietario, riceve 404 come per
    un bersaglio inesistente (vedi test_proprieta)."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    inesistente_id = str(uuid.uuid4())

    risposta = await storico(amministratore, id_bersaglio)
    inesistente = await storico(amministratore, inesistente_id)

    assert risposta.status_code == 404
    assert risposta.json() == inesistente.json()


async def test_bersaglio_inesistente_da_404(utente) -> None:
    """Contratto #11 punto 4: un id che non corrisponde a nessun bersaglio dà 404."""
    risposta = await storico(utente, str(uuid.uuid4()))

    assert risposta.status_code == 404


@pytest.mark.parametrize(
    "parametri",
    [
        pytest.param({}, id="assente"),
        pytest.param({"bersaglio": "non-un-uuid"}, id="non-valido"),
        pytest.param({"bersaglio": ""}, id="vuoto"),
    ],
)
async def test_parametro_bersaglio_assente_o_non_valido_da_422(
    utente, dati_bersaglio, parametri: dict[str, str]
) -> None:
    """Contratto #11 punto 4, RNF-USA-06: senza `bersaglio` o con un valore che non è un id, la
    risposta è 422 con il campo da correggere. Controllo positivo: con un id valido si legge (200).
    """
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    assert (await storico(utente, id_bersaglio)).status_code == 200

    risposta = await utente.get(CAMPAGNE, params=parametri)

    asserisci_errore(risposta, 422, "bersaglio")


async def test_senza_sessione_risponde_401(utente, client, dati_bersaglio) -> None:
    """RNF-SIC-04, contratto #11 punto 4: senza sessione lo storico risponde 401 NON_AUTENTICATO,
    anche con un bersaglio esistente."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await storico(client, id_bersaglio)

    assert risposta.status_code == 401
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"
