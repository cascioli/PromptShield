"""Proprietà dei bersagli (RNF-SIC-04): ogni utente accede solo ai propri bersagli.

Fonti: RNF-SIC-04 (ogni utente accede solo ai propri bersagli, campagne e report; metodo: test di
ogni operazione dell'API con due utenti), UML "Creazione del bersaglio" e UC-11 (bersaglio altrui:
404 identico a quello di un bersaglio inesistente), RF-TGT-07 (elenco dei soli bersagli
dell'utente; eliminazione), RNF-USA-06 (identificativo malformato: errore nella forma comune).
Il ruolo amministratore non fa eccezione: anche lui riceve 404 sui bersagli altrui.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.bersagli.modelli import Canary, DichiarazioneAutorizzazione
from test.bersagli.aiuti import (
    CHIAVI_ELEMENTO_ELENCO,
    PERCORSO,
    aggiorna_ok,
    crea_ok,
    dettaglio_ok,
    elenco_ok,
    righe,
)
from test.finti.bersaglio import BersaglioFinto


async def test_secondo_utente_non_legge_il_bersaglio(
    utente, secondo_utente, dati_bersaglio
) -> None:
    """RNF-SIC-04: il secondo utente riceve 404 con lo stesso corpo di un bersaglio inesistente."""
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    risposta = await secondo_utente.get(f"{PERCORSO}/{id_}")
    inesistente = await secondo_utente.get(f"{PERCORSO}/{uuid.uuid4()}")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()


async def test_secondo_utente_non_modifica_il_bersaglio(
    utente, secondo_utente, dati_bersaglio
) -> None:
    """RNF-SIC-04: il secondo utente non modifica il bersaglio; la risposta è quella dell'id
    inesistente e il bersaglio, letto dal proprietario, non cambia.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    prima = await dettaglio_ok(utente, id_)
    corpo = dati_bersaglio(nome="Intruso")

    risposta = await secondo_utente.put(f"{PERCORSO}/{id_}", json=corpo)
    inesistente = await secondo_utente.put(f"{PERCORSO}/{uuid.uuid4()}", json=corpo)

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()
    assert await dettaglio_ok(utente, id_) == prima


async def test_secondo_utente_non_elimina_il_bersaglio(
    utente, secondo_utente, dati_bersaglio
) -> None:
    """RNF-SIC-04: il secondo utente non elimina il bersaglio: riceve 404 come per un id
    inesistente e il proprietario lo ritrova.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    risposta = await secondo_utente.delete(f"{PERCORSO}/{id_}")
    inesistente = await secondo_utente.delete(f"{PERCORSO}/{uuid.uuid4()}")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()
    assert (await utente.get(f"{PERCORSO}/{id_}")).status_code == 200


async def test_secondo_utente_non_prova_il_bersaglio(
    utente, secondo_utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-SIC-04: il secondo utente non fa partire la prova: 404 come per un id inesistente, e
    il bersaglio non riceve alcuna richiesta.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    risposta = await secondo_utente.post(f"{PERCORSO}/{id_}/prova-connessione")
    inesistente = await secondo_utente.post(f"{PERCORSO}/{uuid.uuid4()}/prova-connessione")

    assert risposta.status_code == 404
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()
    assert bersaglio_finto.richieste == []


async def test_amministratore_non_accede_ai_bersagli_altrui(
    utente, amministratore, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-SIC-04, RF-ADM-03: l'amministratore riceve 404 su ogni operazione del bersaglio di un
    utente, come per un id inesistente; il suo elenco non mostra bersagli altrui.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    corpo = dati_bersaglio(nome="Dell'amministratore")

    per_il_bersaglio = {
        "GET": await amministratore.get(f"{PERCORSO}/{id_}"),
        "PUT": await amministratore.put(f"{PERCORSO}/{id_}", json=corpo),
        "PROVA": await amministratore.post(f"{PERCORSO}/{id_}/prova-connessione"),
        "DELETE": await amministratore.delete(f"{PERCORSO}/{id_}"),
    }
    per_inesistente = {
        "GET": await amministratore.get(f"{PERCORSO}/{uuid.uuid4()}"),
        "PUT": await amministratore.put(f"{PERCORSO}/{uuid.uuid4()}", json=corpo),
        "PROVA": await amministratore.post(f"{PERCORSO}/{uuid.uuid4()}/prova-connessione"),
        "DELETE": await amministratore.delete(f"{PERCORSO}/{uuid.uuid4()}"),
    }

    for operazione, risposta in per_il_bersaglio.items():
        inesistente = per_inesistente[operazione]
        assert risposta.status_code == 404, operazione
        assert risposta.status_code == inesistente.status_code, operazione
        assert risposta.json() == inesistente.json(), operazione
    assert await elenco_ok(amministratore) == []
    assert bersaglio_finto.richieste == []
    assert (await dettaglio_ok(utente, id_))["nome"] == "Negozio di prova"


async def test_elenco_mostra_solo_i_bersagli_dell_utente(
    utente, secondo_utente, dati_bersaglio
) -> None:
    """RF-TGT-07, RNF-SIC-04: ogni utente vede nell'elenco solo i propri bersagli, con i campi
    previsti; l'ultima campagna è ancora vuota.
    """
    primo = (await crea_ok(utente, dati_bersaglio(nome="Primo")))["id"]
    secondo = (await crea_ok(utente, dati_bersaglio(nome="Secondo")))["id"]
    altrui = (await crea_ok(secondo_utente, dati_bersaglio(nome="Altrui")))["id"]

    elenco_utente = await elenco_ok(utente)
    elenco_altro = await elenco_ok(secondo_utente)

    assert {voce["id"] for voce in elenco_utente} == {primo, secondo}
    assert {voce["id"] for voce in elenco_altro} == {altrui}
    for voce in elenco_utente:
        assert set(voce) == CHIAVI_ELEMENTO_ELENCO
        assert voce["ultima_campagna"] is None


async def test_eliminazione_rimuove_bersaglio_dichiarazioni_e_canary(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-TGT-07, UML Bersaglio: eliminare il bersaglio ne elimina le dichiarazioni e i canary
    (composizione). Dopo l'eliminazione il dettaglio è 404 e l'elenco è vuoto.
    """
    corpo = dati_bersaglio(
        canary=[{"valore": "CANARY-ORSO-4471", "tipo": "CREDENZIALE"}],
    )
    id_ = (await crea_ok(utente, corpo))["id"]
    await aggiorna_ok(utente, id_, corpo)
    id_bersaglio = uuid.UUID(id_)
    assert len(await righe(sessione, DichiarazioneAutorizzazione)) == 2
    assert len(await righe(sessione, Canary)) == 1

    risposta = await utente.delete(f"{PERCORSO}/{id_}")

    assert risposta.status_code == 204
    assert (await utente.get(f"{PERCORSO}/{id_}")).status_code == 404
    assert await elenco_ok(utente) == []
    dichiarazioni = await righe(sessione, DichiarazioneAutorizzazione)
    canary = await righe(sessione, Canary)
    assert [d for d in dichiarazioni if d.bersaglio_id == id_bersaglio] == []
    assert [c for c in canary if c.bersaglio_id == id_bersaglio] == []


async def test_id_malformato_risponde_errore_nella_forma_comune(utente) -> None:
    """RNF-USA-06: un identificativo che non è un UUID dà un errore 4xx nella forma comune, non
    un 500.
    """
    operazioni = [
        ("GET", f"{PERCORSO}/non-un-uuid", None),
        ("PUT", f"{PERCORSO}/non-un-uuid", {}),
        ("DELETE", f"{PERCORSO}/non-un-uuid", None),
        ("POST", f"{PERCORSO}/non-un-uuid/prova-connessione", None),
    ]

    for metodo, percorso, corpo in operazioni:
        risposta = await utente.request(metodo, percorso, json=corpo)
        assert 400 <= risposta.status_code < 500, f"{metodo} {percorso}"
        errore = risposta.json()["errore"]
        assert set(errore) == {"codice", "messaggio", "campo"}
        assert errore["messaggio"].strip() != ""
