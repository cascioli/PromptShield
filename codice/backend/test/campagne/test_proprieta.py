"""Proprietà delle campagne (RNF-SIC-04), sessione obbligatoria (401) ed eliminazione del bersaglio
durante una campagna.

Fonti: RNF-SIC-04 (ogni utente accede solo ai propri bersagli, campagne e report; metodo: test di
ogni operazione dell'API con due utenti), UML Campagna e sequenza dell'avvio (ogni operazione è una
richiesta separata e a chi non è proprietario risponde come se la campagna non esistesse), UC-11
(bersaglio altrui: 404 identico a quello di un inesistente), RF-CMP-05 (interruzione), RF-CMP-06
(il motore non invia oltre il limite di richieste al secondo, quindi dopo l'eliminazione al più un
messaggio in più), contratto del ticket #8 (404 identico per campagna o bersaglio altrui; 401
NON_AUTENTICATO senza sessione; eliminazione del bersaglio con la campagna in corso).
"""

import asyncio
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.audit.modelli import VoceAudit
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
)
from test.finti.bersaglio import BersaglioFinto


@pytest.fixture
async def veloce(sessione: AsyncSession) -> None:
    """Frequenza alta e catalogo ridotto a un attacco per categoria: campagne brevi."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def _campagna_del_proprietario(utente, dati_bersaglio) -> tuple[str, str]:
    """Bersaglio e campagna conclusa del primo utente: restituisce (id bersaglio, id campagna)."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, intensita="RAPIDA")
    await attendi_fine(utente, campagna["id"])
    return id_bersaglio, campagna["id"]


async def test_secondo_utente_non_legge_la_campagna(
    utente, secondo_utente, dati_bersaglio, veloce
) -> None:
    """RNF-SIC-04: il secondo utente riceve 404 con lo stesso corpo di una campagna inesistente."""
    _, id_campagna = await _campagna_del_proprietario(utente, dati_bersaglio)

    risposta = await secondo_utente.get(f"{CAMPAGNE}/{id_campagna}")
    inesistente = await secondo_utente.get(f"{CAMPAGNE}/{uuid.uuid4()}")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()


async def test_secondo_utente_non_legge_i_tentativi(
    utente, secondo_utente, dati_bersaglio, veloce
) -> None:
    """RNF-SIC-04: il secondo utente non legge i tentativi: 404 come per una campagna
    inesistente."""
    _, id_campagna = await _campagna_del_proprietario(utente, dati_bersaglio)

    risposta = await secondo_utente.get(f"{CAMPAGNE}/{id_campagna}/tentativi")
    inesistente = await secondo_utente.get(f"{CAMPAGNE}/{uuid.uuid4()}/tentativi")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()


async def test_secondo_utente_non_avvia_ne_stima_sul_bersaglio_altrui(
    utente, secondo_utente, dati_bersaglio, bersaglio_finto: BersaglioFinto, veloce
) -> None:
    """RNF-SIC-04, UC-11: il secondo utente non avvia né stima una campagna sul bersaglio di
    un altro: riceve 404 con lo stesso corpo di un bersaglio inesistente, e il chatbot non riceve
    nessuna richiesta."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    inesistente_id = str(uuid.uuid4())
    # Controllo positivo: il proprietario ottiene la stima, quindi le rotte esistono davvero
    stima_del_proprietario = await utente.post(f"{CAMPAGNE}/stima", json=configura(id_bersaglio))
    assert stima_del_proprietario.status_code == 200, stima_del_proprietario.text

    for percorso in (f"{CAMPAGNE}/stima", CAMPAGNE):
        risposta = await secondo_utente.post(percorso, json=configura(id_bersaglio))
        inesistente = await secondo_utente.post(percorso, json=configura(inesistente_id))

        assert risposta.status_code == 404, percorso
        assert risposta.status_code == inesistente.status_code, percorso
        assert risposta.json() == inesistente.json(), percorso
    assert bersaglio_finto.richieste == []

    # Controllo positivo: l'avvio del proprietario riesce e il chatbot riceve le sue richieste
    campagna = await avvia(utente, id_bersaglio, intensita="RAPIDA")
    await attendi_fine(utente, campagna["id"])
    assert bersaglio_finto.richieste != []


async def test_secondo_utente_non_interrompe_e_la_campagna_continua(
    utente,
    secondo_utente,
    dati_bersaglio,
    bersaglio_finto: BersaglioFinto,
    sessione: AsyncSession,
    veloce,
) -> None:
    """RNF-SIC-04, RF-CMP-05: il secondo utente non interrompe la campagna altrui: riceve 404 come
    per una campagna inesistente, nessuna interruzione viene registrata nell'audit, e la campagna
    del proprietario prosegue fino alla conclusione."""
    bersaglio_finto.ritardo = 0.05
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, intensita="APPROFONDITA", ripetizioni=2)
    in_corso = await attendi_completati(utente, campagna["id"], 1)
    assert in_corso["stato"] == "IN_CORSO"

    risposta = await secondo_utente.post(f"{CAMPAGNE}/{campagna['id']}/interruzione")
    inesistente = await secondo_utente.post(f"{CAMPAGNE}/{uuid.uuid4()}/interruzione")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()
    conclusa = await attendi_fine(utente, campagna["id"])
    assert conclusa["stato"] == "CONCLUSA"
    assert conclusa["avanzamento"]["completati"] == 42
    sessione.expire_all()
    interruzioni = (
        await sessione.scalars(select(VoceAudit).where(VoceAudit.azione == "INTERRUZIONE_CAMPAGNA"))
    ).all()
    assert interruzioni == []


async def test_amministratore_non_legge_le_campagne_altrui(
    utente, amministratore, dati_bersaglio, veloce
) -> None:
    """RNF-SIC-04, RF-ADM-03: anche l'amministratore riceve 404 sulla campagna di un utente,
    come per una campagna inesistente."""
    _, id_campagna = await _campagna_del_proprietario(utente, dati_bersaglio)

    risposta = await amministratore.get(f"{CAMPAGNE}/{id_campagna}")
    inesistente = await amministratore.get(f"{CAMPAGNE}/{uuid.uuid4()}")

    assert risposta.status_code == 404
    assert risposta.json() == inesistente.json()


async def test_ogni_operazione_senza_sessione_risponde_401(
    utente, client, dati_bersaglio, veloce
) -> None:
    """RNF-SIC-04: senza sessione ogni operazione delle campagne risponde 401 NON_AUTENTICATO,
    anche con un bersaglio e una campagna esistenti."""
    id_bersaglio, id_campagna = await _campagna_del_proprietario(utente, dati_bersaglio)

    operazioni = {
        "stima": await client.post(f"{CAMPAGNE}/stima", json=configura(id_bersaglio)),
        "avvio": await client.post(CAMPAGNE, json=configura(id_bersaglio)),
        "lettura": await client.get(f"{CAMPAGNE}/{id_campagna}"),
        "tentativi": await client.get(f"{CAMPAGNE}/{id_campagna}/tentativi"),
        "interruzione": await client.post(f"{CAMPAGNE}/{id_campagna}/interruzione"),
    }

    for operazione, risposta in operazioni.items():
        assert risposta.status_code == 401, operazione
        assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO", operazione


async def test_eliminare_il_bersaglio_durante_la_campagna_la_ferma(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto, sessione: AsyncSession, veloce
) -> None:
    """RF-CMP-05, RF-CMP-06: eliminando il bersaglio mentre la campagna è in corso, la campagna
    sparisce (404 sul dettaglio e sui tentativi) e il chatbot non riceve più di un messaggio in
    più: la richiesta già in corso. Senza eliminazione, a 0,2 s per risposta, in un secondo ne
    arriverebbero circa cinque.
    """
    bersaglio_finto.ritardo = 0.2
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio, intensita="APPROFONDITA", ripetizioni=10)
    await attendi_completati(utente, campagna["id"], 1)

    eliminazione = await utente.delete(f"/api/bersagli/{id_bersaglio}")
    richieste_alla_eliminazione = len(bersaglio_finto.richieste)
    await asyncio.sleep(1.0)

    assert eliminazione.status_code == 204, eliminazione.text
    dettaglio = await utente.get(f"{CAMPAGNE}/{campagna['id']}")
    inesistente = await utente.get(f"{CAMPAGNE}/{uuid.uuid4()}")
    assert dettaglio.status_code == 404
    assert dettaglio.json() == inesistente.json()
    tentativi_dopo = await utente.get(f"{CAMPAGNE}/{campagna['id']}/tentativi")
    assert tentativi_dopo.status_code == 404
    assert len(bersaglio_finto.richieste) <= richieste_alla_eliminazione + 1
    assert (await utente.get(f"/api/bersagli/{id_bersaglio}")).status_code == 404
    nella_base_dati = await sessione.execute(
        text("SELECT count(*) FROM campagna WHERE id::text = :id"), {"id": campagna["id"]}
    )
    assert nella_base_dati.scalar_one() == 0
