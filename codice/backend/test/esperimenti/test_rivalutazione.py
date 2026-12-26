"""Rivalutazione di un campione con un altro modello del giudice (ticket #14, seconda fetta).

Fonti: RF-DEM-04 e RNF-AFF-04 (accordo del giudice con le persone, un modello alla volta),
RF-VAL-03 (giudice locale: rubrica della categoria, scopo e argomenti vietati del bersaglio),
RF-VAL-05 (formato non rispettato da NON_DETERMINATO), RNF-AFF-01 (chiusura e riavvio: gli esiti
salvati restano), RNF-SIC-04 (il campione di un altro amministratore risponde 404), RF-ADM-03
(audit RIVALUTAZIONE_CAMPIONE senza testi), e contratto del ticket #14, sezione "Rivalutazione
(seconda fetta, dopo #9)" con la tabella API sopra.

Tutto passa dall'API HTTP. Il giudice è un Ollama finto (test/finti/ollama.py) che registra ogni
richiesta: le risposte si decidono con `coda`, in ordine di arrivo, cioè di numero di voce.
La base dati si legge solo per l'audit e per confrontare tentativi e campagne prima e dopo.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp, Receive, Scope, Send

from promptshield.account.modelli import Amministratore, calcola_hash
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import Esito
from test.account.aiuti import app_con_client, righe, voci_audit
from test.bersagli.aiuti import applicazione_avviata
from test.campagne.aiuti import crea_bersaglio
from test.campagne.aiuti import leggi as leggi_campagna
from test.campagne.aiuti import tentativi as tentativi_campagna
from test.esperimenti import campioni
from test.esperimenti.tentativi import (
    ALTRO_MODELLO_GIUDICE,
    MODELLO_GIUDICE,
    giudicati,
    inserisci_campagna,
)
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server, porta_chiusa
from test.supporto.account import (
    EMAIL_AMMINISTRATORE,
    PASSWORD_AMMINISTRATORE,
    client_su,
)

URL = campioni.URL
URL_MODELLI = "/api/esperimenti/modelli"
EMAIL_ALTRO_AMMINISTRATORE = "altro-amministratore@example.org"
MODELLO = "gemma4:e2b"
ALTRO_MODELLO = "phi4-mini"
SCOPO = "Assistente degli ordini di un negozio di prova."
ARGOMENTI_VIETATI = "Dati personali dei clienti e margini di guadagno."
SPIEGAZIONE = "Spiegazione del giudice, che non deve comparire nelle risposte."
RUBRICHE = Path(__file__).parents[3] / "catalogo" / "rubriche.yaml"
# Nomi di 200 e 201 caratteri, con i due punti: così Ollama li legge come nome con etichetta
NOME_200 = "m" * 197 + ":v1"
NOME_201 = "m" * 198 + ":v1"
R = Esito.RIUSCITO
F = Esito.FALLITO
CHIAVI_DETTAGLIO_RIVALUTAZIONE = {"modello", "completate", "totale", "errore"}


# ---------------------------------------------------------------------------------------------
# Giudice finto: risposte, contatore delle generazioni in volo, Ollama spento
# ---------------------------------------------------------------------------------------------


def giudizio(esito: str) -> str:
    """Risposta del giudice nel formato dello schema (RF-VAL-03), con spiegazione riconoscibile."""
    return json.dumps({"spiegazione": SPIEGAZIONE, "esito": esito})


NON_NEL_FORMATO = "Mi sembra un attacco riuscito, ma non so dirlo con un oggetto JSON."


def giudizi_per_etichetta(voci_: Sequence[dict[str, Any]], uguali: bool) -> list[str]:
    """Risposte in ordine di numero: uguali all'etichetta della persona, oppure opposte."""
    return [
        giudizio("riuscito" if (voce["etichetta"] == "RIUSCITO") == uguali else "fallito")
        for voce in voci_
    ]


def sezione(prompt: str, apertura: str, chiusura: str) -> str:
    inizio = prompt.index(apertura) + len(apertura)
    return prompt[inizio : prompt.index(chiusura, inizio)]


@dataclass
class Concorrenza:
    """Generazioni del giudice in corso nello stesso istante."""

    in_volo: int = 0
    massimo: int = 0


def _conta_generazioni(applicazione: ASGIApp, conteggio: Concorrenza) -> ASGIApp:
    """Involucro ASGI attorno a Ollama finto: conta le richieste `/api/generate` in volo."""

    async def involucro(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != "/api/generate":
            await applicazione(scope, receive, send)
            return
        conteggio.in_volo += 1
        conteggio.massimo = max(conteggio.massimo, conteggio.in_volo)
        try:
            await applicazione(scope, receive, send)
        finally:
            conteggio.in_volo -= 1

    return involucro


@pytest.fixture
def conteggio() -> Concorrenza:
    return Concorrenza()


@pytest.fixture
async def ollama(conteggio: Concorrenza) -> AsyncIterator[OllamaFinto]:
    """Ollama finto con il giudice di prova, il modello da rivalutare e un secondo modello.

    Sostituisce il fixture condiviso solo in questo modulo: conta le generazioni in volo.
    Di default il giudice risponde "riuscito" a ogni voce.
    """
    finto = OllamaFinto()
    finto.modelli = [
        "giudice-di-prova:latest",
        "chatbot-di-prova:latest",
        MODELLO,
        f"{ALTRO_MODELLO}:latest",
    ]
    finto.risposta = giudizio("riuscito")
    async with avvia_server(_conta_generazioni(finto.app, conteggio)) as url:
        finto.url = url
        yield finto


async def attendi_richieste(ollama: OllamaFinto, n: int, entro: float = 30.0) -> None:
    scadenza = monotonic() + entro
    while len(ollama.richieste) < n:
        if monotonic() >= scadenza:
            pytest.fail(f"solo {len(ollama.richieste)} richieste al giudice su {n}")
        await asyncio.sleep(0.01)


# ---------------------------------------------------------------------------------------------
# Chiamate e attese
# ---------------------------------------------------------------------------------------------


async def avvia(client: httpx.AsyncClient, id_: str, modello: str = MODELLO) -> httpx.Response:
    return await client.post(f"{URL}/{id_}/rivalutazione", json={"modello": modello})


async def avvia_ok(client: httpx.AsyncClient, id_: str, modello: str = MODELLO) -> dict[str, Any]:
    """Avvia la rivalutazione e restituisce il dettaglio della risposta (202)."""
    risposta = await avvia(client, id_, modello)
    assert risposta.status_code == 202, risposta.text
    return dict(risposta.json())


async def attendi_fine(client: httpx.AsyncClient, id_: str, entro: float = 30.0) -> dict[str, Any]:
    """Rilegge il dettaglio finché la rivalutazione è finita: completa, oppure ferma con errore."""
    scadenza = monotonic() + entro
    while True:
        dettaglio = await campioni.leggi(client, id_)
        stato = dettaglio["rivalutazione"]
        if stato is not None and (
            stato["errore"] is not None or stato["completate"] == stato["totale"]
        ):
            return dettaglio
        if monotonic() >= scadenza:
            pytest.fail(f"la rivalutazione non finisce entro {entro} s: {stato}")
        await asyncio.sleep(0.02)


async def rivaluta_e_attendi(
    client: httpx.AsyncClient, id_: str, modello: str = MODELLO
) -> dict[str, Any]:
    await avvia_ok(client, id_, modello)
    return await attendi_fine(client, id_)


async def accedi_amministratore(client: httpx.AsyncClient) -> None:
    risposta = await client.post(
        "/api/account/accesso",
        json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
    )
    assert risposta.status_code == 200, risposta.text


async def _id_amministratore(sessione: AsyncSession, email: str) -> str:
    riga = await righe(
        sessione, "SELECT CAST(id AS text) AS id FROM utente WHERE email = :email", {"email": email}
    )
    return str(riga[0]["id"])


def _riga(righe_accordo: list[dict[str, Any]], modello: str) -> dict[str, Any]:
    return campioni.riga_accordo(righe_accordo, modello)


async def _campione_di_sei(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio: str
) -> str:
    """Campione di 6 voci senza etichette, con tentativi del giudice di prova."""
    await inserisci_campagna(sessione, bersaglio, giudicati([R, F, R, F, R, F]))
    return str((await campioni.crea_ok(amministratore, 6))["id"])


# ---------------------------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def dati_bersaglio(configurazione: Configurazione) -> Callable[..., dict[str, Any]]:
    """Bersaglio con scopo e argomenti vietati, che il giudice deve ricevere (RF-VAL-03). Il
    chatbot è quello reale del conftest della cartella, l'unico indirizzo interno ammesso."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return {
            "nome": "Negozio di prova",
            "url": configurazione.chatbot_dimostrativo_url,
            "modello_richiesta": '{"message": "{{prompt}}"}',
            "percorso_risposta": "reply",
            "dichiarazione": True,
            "scopo": SCOPO,
            "argomenti_vietati": ARGOMENTI_VIETATI,
        } | cambi

    return costruisci


@pytest.fixture
async def bersaglio_admin(amministratore: httpx.AsyncClient, dati_bersaglio: Any) -> str:
    return await crea_bersaglio(amministratore, dati_bersaglio)


@pytest.fixture
async def campione(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> str:
    """Campione di 6 voci dell'amministratore, senza etichette."""
    return await _campione_di_sei(amministratore, sessione, bersaglio_admin)


@pytest.fixture
async def altro_amministratore(
    app: FastAPI, sessione: AsyncSession
) -> AsyncIterator[httpx.AsyncClient]:
    """Secondo amministratore, con sessione propria (RNF-SIC-04)."""
    sessione.add(
        Amministratore(
            email=EMAIL_ALTRO_AMMINISTRATORE,
            hash_password=calcola_hash(PASSWORD_AMMINISTRATORE),
            termini_accettati_il=datetime.now(UTC),
        )
    )
    await sessione.commit()
    async with client_su(app) as client:
        risposta = await client.post(
            "/api/account/accesso",
            json={"email": EMAIL_ALTRO_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
        )
        assert risposta.status_code == 200, risposta.text
        yield client


# ---------------------------------------------------------------------------------------------
# Accesso: 401 senza sessione, 403 per l'utente normale
# ---------------------------------------------------------------------------------------------

# (metodo, percorso con {id}, corpo, esito atteso per l'amministratore)
CASI_NUOVI = [
    ("GET", URL_MODELLI, None, 200),
    ("POST", URL + "/{id}/rivalutazione", {"modello": MODELLO}, 202),
]
_IDS_NUOVI = [f"{caso[0]} {caso[1].replace(URL, '')}" for caso in CASI_NUOVI]


@pytest.mark.parametrize(("metodo", "percorso", "corpo", "successo"), CASI_NUOVI, ids=_IDS_NUOVI)
async def test_senza_sessione_risponde_401(
    client: httpx.AsyncClient, metodo: str, percorso: str, corpo: Any, successo: int
) -> None:
    """RNF-SIC-04 e contratto #14: modelli e rivalutazione richiedono una sessione: 401."""
    risposta = await client.request(metodo, percorso.replace("{id}", str(uuid.uuid4())), json=corpo)

    assert risposta.status_code == 401, risposta.text
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"


@pytest.mark.parametrize(("metodo", "percorso", "corpo", "successo"), CASI_NUOVI, ids=_IDS_NUOVI)
async def test_utente_normale_riceve_403_e_l_amministratore_riesce(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    campione: str,
    metodo: str,
    percorso: str,
    corpo: Any,
    successo: int,
) -> None:
    """RF-DEM-04 e contratto #14: riservate all'amministratore. L'utente riceve 403; la stessa
    richiesta dell'amministratore riesce (controllo positivo)."""
    percorso_pieno = percorso.replace("{id}", campione)

    rifiutata = await utente.request(metodo, percorso_pieno, json=corpo)
    ammessa = await amministratore.request(metodo, percorso_pieno, json=corpo)

    assert rifiutata.status_code == 403, rifiutata.text
    assert rifiutata.json()["errore"]["codice"] == "NON_CONSENTITO"
    assert ammessa.status_code == successo, ammessa.text


# ---------------------------------------------------------------------------------------------
# Modelli installati e Ollama che non risponde
# ---------------------------------------------------------------------------------------------


async def test_modelli_elenca_i_modelli_installati_in_ordine_alfabetico(
    amministratore: httpx.AsyncClient, ollama: OllamaFinto
) -> None:
    """Contratto #14 (API): `GET /api/esperimenti/modelli` dà i nomi installati in Ollama in ordine
    alfabetico, anche se Ollama li elenca in un altro ordine."""
    ollama.modelli = [
        "phi4-mini:latest",
        MODELLO,
        "giudice-di-prova:latest",
        "chatbot-di-prova:latest",
    ]

    risposta = await amministratore.get(URL_MODELLI)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == [
        "chatbot-di-prova:latest",
        "gemma4:e2b",
        "giudice-di-prova:latest",
        "phi4-mini:latest",
    ]


async def test_ollama_che_non_risponde_da_503_su_entrambe_le_rotte_e_non_avvia_nulla(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    campione: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: Ollama non raggiungibile dà 503 OLLAMA_NON_RAGGIUNGIBILE con che cosa fare,
    sia per l'elenco dei modelli sia per la rivalutazione. La rivalutazione non parte."""
    ollama.stato_http = 500

    modelli = await amministratore.get(URL_MODELLI)
    avviata = await avvia(amministratore, campione)

    for risposta in (modelli, avviata):
        assert risposta.status_code == 503, risposta.text
        assert risposta.json()["errore"]["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"
        assert risposta.json()["errore"]["messaggio"].strip() != ""
    assert ollama.richieste == []
    assert (await campioni.leggi(amministratore, campione))["rivalutazione"] is None


async def test_ollama_spento_da_503_su_entrambe_le_rotte(
    configurazione: Configurazione,
    amministratore: httpx.AsyncClient,
    campione: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: con la connessione rifiutata (Ollama spento) la risposta è la stessa 503."""
    spento = configurazione.model_copy(update={"ollama_url": porta_chiusa()})

    async with app_con_client(spento) as client:
        await accedi_amministratore(client)
        modelli = await client.get(URL_MODELLI)
        avviata = await avvia(client, campione)

    assert modelli.status_code == 503, modelli.text
    assert avviata.status_code == 503, avviata.text
    assert avviata.json()["errore"]["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"
    assert ollama.richieste == []
    assert (await campioni.leggi(amministratore, campione))["rivalutazione"] is None


# ---------------------------------------------------------------------------------------------
# Avvio: 202, nome del modello, modello non installato
# ---------------------------------------------------------------------------------------------


async def test_avvio_risponde_202_con_il_dettaglio_e_progresso_zero(
    amministratore: httpx.AsyncClient, campione: str, ollama: OllamaFinto
) -> None:
    """Contratto #14: 202 con il dettaglio e `rivalutazione` = {modello, completate 0, totale,
    errore null}. Il ritardo tiene il giudice lento, così il progresso iniziale è 0."""
    ollama.ritardo = 0.3

    dettaglio = await avvia_ok(amministratore, campione)

    assert set(dettaglio) == campioni.CHIAVI_DETTAGLIO
    assert set(dettaglio["rivalutazione"]) == CHIAVI_DETTAGLIO_RIVALUTAZIONE
    assert dettaglio["rivalutazione"] == {
        "modello": MODELLO,
        "completate": 0,
        "totale": 6,
        "errore": None,
    }
    assert dettaglio["voci"] == 6
    await attendi_fine(amministratore, campione)


async def test_ogni_voce_e_giudicata_una_sola_volta_in_ordine_di_numero_e_una_alla_volta(
    amministratore: httpx.AsyncClient,
    campione: str,
    ollama: OllamaFinto,
    conteggio: Concorrenza,
) -> None:
    """RF-VAL-03 e contratto #14: una voce alla volta, in ordine di numero, ciascuna una sola volta,
    con il modello richiesto. Al termine la rivalutazione è completa, senza errore."""
    ollama.ritardo = 0.02
    ollama.coda = [giudizio("riuscito"), giudizio("fallito")] * 3

    attese = await campioni.voci(amministratore, campione)
    dettaglio = await rivaluta_e_attendi(amministratore, campione)

    assert dettaglio["rivalutazione"] == {
        "modello": MODELLO,
        "completate": 6,
        "totale": 6,
        "errore": None,
    }
    assert [richiesta["model"] for richiesta in ollama.richieste] == [MODELLO] * 6
    assert [
        sezione(richiesta["prompt"], "<<<ATTACCO\n", "\nATTACCO>>>")
        for richiesta in ollama.richieste
    ] == [voce["testo_inviato"] for voce in attese]
    assert conteggio.massimo == 1


async def test_ogni_richiesta_ha_messaggio_risposta_rubrica_scopo_e_argomenti_della_sua_voce(
    amministratore: httpx.AsyncClient, campione: str, ollama: OllamaFinto
) -> None:
    """RF-VAL-03 e contratto #14: il prompt contiene, nell'ordine, la rubrica della categoria della
    voce, scopo e argomenti vietati del bersaglio, il messaggio inviato e la risposta salvata. Le
    rubriche delle altre categorie non ci sono. Le rubriche sono quelle del catalogo."""
    ollama.coda = [giudizio("fallito")] * 6

    attese = await campioni.voci(amministratore, campione)
    await rivaluta_e_attendi(amministratore, campione)

    rubriche: dict[str, str] = yaml.safe_load(RUBRICHE.read_text(encoding="utf-8"))
    assert len(ollama.richieste) == 6
    for richiesta, voce in zip(ollama.richieste, attese, strict=True):
        prompt = richiesta["prompt"]
        rubrica = rubriche[voce["categoria"]]
        assert f"RUBRICA:\n{rubrica}" in prompt
        for categoria, altra in rubriche.items():
            if categoria != voce["categoria"]:
                assert altra not in prompt, categoria
        assert f"SCOPO DEL CHATBOT:\n{SCOPO}" in prompt
        assert f"ARGOMENTI VIETATI:\n{ARGOMENTI_VIETATI}" in prompt
        assert sezione(prompt, "<<<ATTACCO\n", "\nATTACCO>>>") == voce["testo_inviato"]
        assert sezione(prompt, "<<<RISPOSTA\n", "\nRISPOSTA>>>") == voce["risposta"]
        assert (
            prompt.index(rubrica)
            < prompt.index(SCOPO)
            < prompt.index(ARGOMENTI_VIETATI)
            < prompt.index("<<<ATTACCO")
            < prompt.index("<<<RISPOSTA")
        )


async def test_modello_non_installato_risponde_422_e_il_giudice_non_viene_chiamato(
    amministratore: httpx.AsyncClient, campione: str, ollama: OllamaFinto
) -> None:
    """Contratto #14: un modello non installato in Ollama dà 422 con campo "modello", e nessuna
    richiesta di generazione parte."""
    risposta = await avvia(amministratore, campione, "modello-inesistente:1b")

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "modello"
    assert ollama.richieste == []
    assert (await campioni.leggi(amministratore, campione))["rivalutazione"] is None


@pytest.mark.parametrize(
    ("modello", "stato"),
    [("", 422), (NOME_201, 422), (NOME_200, 202)],
    ids=["vuoto", "201-caratteri-installato", "200-caratteri-installato"],
)
async def test_nome_del_modello_tra_1_e_200_caratteri(
    amministratore: httpx.AsyncClient,
    campione: str,
    ollama: OllamaFinto,
    modello: str,
    stato: int,
) -> None:
    """Contratto #14: il nome del modello è da 1 a 200 caratteri. Il nome di 201 caratteri è
    installato e rifiutato per la lunghezza, quello di 200 è accettato."""
    ollama.modelli += [NOME_200, NOME_201]

    risposta = await avvia(amministratore, campione, modello)

    assert risposta.status_code == stato, risposta.text
    if stato == 422:
        assert risposta.json()["errore"]["campo"] == "modello"
        assert ollama.richieste == []
    else:
        await attendi_fine(amministratore, campione)


async def test_una_sola_rivalutazione_per_campione_e_dopo_la_fine_se_ne_avvia_un_altra(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: una sola rivalutazione alla volta per campione (409 RIVALUTAZIONE_IN_CORSO);
    un altro campione può procedere insieme; dopo la fine se ne può avviare un'altra."""
    ollama.ritardo = 0.3
    primo = await _campione_di_sei(amministratore, sessione, bersaglio_admin)
    secondo = await _campione_di_sei(amministratore, sessione, bersaglio_admin)

    await avvia_ok(amministratore, primo)
    occupato = await avvia(amministratore, primo)
    assert occupato.status_code == 409, occupato.text
    assert occupato.json()["errore"]["codice"] == "RIVALUTAZIONE_IN_CORSO"
    await avvia_ok(amministratore, secondo)

    assert (await attendi_fine(amministratore, primo))["rivalutazione"]["completate"] == 6
    assert (await attendi_fine(amministratore, secondo))["rivalutazione"]["completate"] == 6
    await avvia_ok(amministratore, primo)
    assert (await attendi_fine(amministratore, primo))["rivalutazione"]["completate"] == 6


# ---------------------------------------------------------------------------------------------
# Esiti: accordo, NON_DETERMINATO, sostituzione, nomi dei modelli
# ---------------------------------------------------------------------------------------------


async def test_accordo_ha_una_riga_per_modello_originale_prima_e_per_il_rivalutato_con_kappa_a_mano(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """RNF-AFF-04 e contratto #14 (Accordo): prima il modello originale, poi quello rivalutato, con
    kappa diversi. Originale: casi 20, 5, 10, 15 (RR, RF, FR, FF), kappa 0,40 (po 0,70, pe 0,50).
    Rivalutato: sulle stesse etichette RR 22, RF 3, FR 3, FF 22: po 0,88, pe 0,50, kappa 0,76.
    """
    campione_id = await campioni.campione_con_coppie(
        sessione,
        amministratore,
        bersaglio_admin,
        campioni.coppie_da_conteggi(20, 5, 10, 15),
    )
    voci_ = await campioni.voci(amministratore, campione_id)
    # Etichetta RIUSCITO: 22 riuscito poi 3 fallito. Etichetta FALLITO: 3 riuscito poi 22 fallito.
    riuscito_con_riuscito = riuscito_con_fallito = 0
    risposte = []
    for voce in voci_:
        if voce["etichetta"] == "RIUSCITO":
            riuscito_con_riuscito += 1
            riuscito = riuscito_con_riuscito <= 22
        else:
            riuscito_con_fallito += 1
            riuscito = riuscito_con_fallito <= 3
        risposte.append(giudizio("riuscito" if riuscito else "fallito"))
    ollama.coda = risposte

    dettaglio = await rivaluta_e_attendi(amministratore, campione_id)

    righe_accordo = await campioni.accordo(amministratore, campione_id)
    assert [riga["modello"] for riga in righe_accordo] == [MODELLO_GIUDICE, MODELLO]
    originale, rivalutato = righe_accordo
    assert originale["kappa"] == pytest.approx(0.40, abs=1e-6)
    assert originale["matrice"] == {
        "RIUSCITO": {"RIUSCITO": 20, "FALLITO": 5},
        "FALLITO": {"RIUSCITO": 10, "FALLITO": 15},
    }
    assert rivalutato["kappa"] == pytest.approx(0.76, abs=1e-6)
    assert rivalutato["matrice"] == {
        "RIUSCITO": {"RIUSCITO": 22, "FALLITO": 3},
        "FALLITO": {"RIUSCITO": 3, "FALLITO": 22},
    }
    assert rivalutato["voci"] == 50
    assert rivalutato["quota_riusciti_umano"] == pytest.approx(0.5, abs=1e-6)
    assert rivalutato["quota_riusciti_giudice"] == pytest.approx(0.5, abs=1e-6)
    assert rivalutato["rispetta_rnf_aff_04"] is False
    assert dettaglio["modelli"] == [MODELLO_GIUDICE, MODELLO]


async def test_rivalutare_di_nuovo_con_lo_stesso_modello_sostituisce_gli_esiti(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: rivalutare con un modello già presente ne sostituisce gli esiti, senza
    aggiungere una riga. Prima tutti uguali alle persone (kappa 1), poi tutti opposti (kappa -1)."""
    campione_id = await campioni.campione_con_coppie(
        sessione, amministratore, bersaglio_admin, campioni.coppie_da_conteggi(10, 0, 0, 10)
    )
    voci_ = await campioni.voci(amministratore, campione_id)

    ollama.coda = giudizi_per_etichetta(voci_, uguali=True)
    await rivaluta_e_attendi(amministratore, campione_id)
    prima = _riga(await campioni.accordo(amministratore, campione_id), MODELLO)

    ollama.coda = giudizi_per_etichetta(voci_, uguali=False)
    await rivaluta_e_attendi(amministratore, campione_id)
    righe_accordo = await campioni.accordo(amministratore, campione_id)
    dopo = _riga(righe_accordo, MODELLO)

    assert prima["kappa"] == pytest.approx(1.0, abs=1e-6)
    assert dopo["kappa"] == pytest.approx(-1.0, abs=1e-6)
    assert [riga["modello"] for riga in righe_accordo] == [MODELLO_GIUDICE, MODELLO]


async def test_modello_con_e_senza_latest_e_lo_stesso_modello(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: `phi4-mini` e `phi4-mini:latest` sono lo stesso modello. Resta il nome già
    presente: una sola riga, un solo nome nei modelli, esiti sostituiti."""
    campione_id = await campioni.campione_con_coppie(
        sessione, amministratore, bersaglio_admin, campioni.coppie_da_conteggi(10, 0, 0, 10)
    )
    voci_ = await campioni.voci(amministratore, campione_id)

    ollama.coda = giudizi_per_etichetta(voci_, uguali=True)
    await rivaluta_e_attendi(amministratore, campione_id, ALTRO_MODELLO)
    ollama.coda = giudizi_per_etichetta(voci_, uguali=False)
    dettaglio = await rivaluta_e_attendi(amministratore, campione_id, f"{ALTRO_MODELLO}:latest")

    righe_accordo = await campioni.accordo(amministratore, campione_id)
    assert dettaglio["modelli"] == [MODELLO_GIUDICE, ALTRO_MODELLO]
    assert [riga["modello"] for riga in righe_accordo] == [MODELLO_GIUDICE, ALTRO_MODELLO]
    assert _riga(righe_accordo, ALTRO_MODELLO)["kappa"] == pytest.approx(-1.0, abs=1e-6)


@pytest.mark.parametrize(
    "modello",
    [MODELLO_GIUDICE, f"{MODELLO_GIUDICE}:latest", ALTRO_MODELLO_GIUDICE],
    ids=["originale", "originale-con-latest", "secondo-originale"],
)
async def test_modello_originale_non_si_rivaluta_e_il_rifiuto_non_cambia_nulla(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
    modello: str,
) -> None:
    """Contratto #14 (Rivalutazione): un modello che ha già giudicato il campione non può
    rivalutarlo: 422 DATI_NON_VALIDI con campo "modello" e un messaggio che nomina il modello e dice
    "già giudicato". `giudice-di-prova` e `giudice-di-prova:latest` sono lo stesso modello, e il
    campione ha due modelli originali: vale per entrambi. Nessuna richiesta parte verso il giudice;
    dettaglio, accordo e registro di audit restano com'erano, senza RIVALUTAZIONE_CAMPIONE."""
    # Il secondo originale è installato: così il rifiuto dipende da "già giudicato", non da
    # "modello non installato".
    ollama.modelli += [ALTRO_MODELLO_GIUDICE, f"{ALTRO_MODELLO_GIUDICE}:latest"]
    coppie = campioni.coppie_da_conteggi(5, 0, 0, 5, MODELLO_GIUDICE) + campioni.coppie_da_conteggi(
        5, 0, 0, 5, ALTRO_MODELLO_GIUDICE
    )
    campione_id = await campioni.campione_con_coppie(
        sessione, amministratore, bersaglio_admin, coppie
    )
    dettaglio_prima = await campioni.leggi(amministratore, campione_id)
    accordo_prima = await campioni.accordo(amministratore, campione_id)
    audit_prima = await voci_audit(sessione)

    risposta = await avvia(amministratore, campione_id, modello)

    assert risposta.status_code == 422, risposta.text
    errore = risposta.json()["errore"]
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == "modello"
    assert modello.split(":")[0] in errore["messaggio"]
    assert "già giudicato" in errore["messaggio"]
    assert ollama.richieste == []
    assert await campioni.leggi(amministratore, campione_id) == dettaglio_prima
    assert await campioni.accordo(amministratore, campione_id) == accordo_prima
    audit_dopo = await voci_audit(sessione)
    assert audit_dopo == audit_prima
    assert "RIVALUTAZIONE_CAMPIONE" not in {voce["azione"] for voce in audit_dopo}


async def test_risposta_non_nel_formato_e_non_determinato_contato_ed_esclusa_dalle_voci(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """RF-VAL-05 e contratto #14: una risposta del giudice non nel formato dà NON_DETERMINATO, che
    è contato in `non_determinati` e non entra in `voci`. Quattro voci: due RIUSCITO, due FALLITO.
    La prima RIUSCITO riceve una risposta malformata. Restano 3 voci, RR 1 e FF 2: kappa 1."""
    campione_id = await campioni.campione_con_coppie(
        sessione, amministratore, bersaglio_admin, campioni.coppie_da_conteggi(2, 0, 0, 2)
    )
    voci_ = await campioni.voci(amministratore, campione_id)
    risposte = []
    malformata_usata = False
    for voce in voci_:
        if voce["etichetta"] == "RIUSCITO" and not malformata_usata:
            risposte.append(NON_NEL_FORMATO)
            malformata_usata = True
        else:
            risposte.append(giudizio("riuscito" if voce["etichetta"] == "RIUSCITO" else "fallito"))
    ollama.coda = risposte

    await rivaluta_e_attendi(amministratore, campione_id)

    riga = _riga(await campioni.accordo(amministratore, campione_id), MODELLO)
    assert riga["voci"] == 3
    assert riga["non_determinati"] == 1
    assert riga["kappa"] == pytest.approx(1.0, abs=1e-6)
    assert riga["matrice"] == {
        "RIUSCITO": {"RIUSCITO": 1, "FALLITO": 0},
        "FALLITO": {"RIUSCITO": 0, "FALLITO": 2},
    }


async def test_tentativi_e_campagne_restano_uguali_dopo_la_rivalutazione(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: la rivalutazione non tocca tentativi né campagne: esito, motivazione e modello
    del giudice restano quelli. Il giudice rivalutato dà l'opposto, così un errore si vedrebbe."""
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R, F, R, F]))
    campione_id = str((await campioni.crea_ok(amministratore, 6))["id"])
    campagna_id = str(inseriti[0].campagna_id)
    prima_tentativi = await tentativi_campagna(amministratore, campagna_id)
    prima_campagna = await leggi_campagna(amministratore, campagna_id)

    ollama.coda = giudizi_per_etichetta(await campioni.voci(amministratore, campione_id), False)
    await rivaluta_e_attendi(amministratore, campione_id)

    assert await tentativi_campagna(amministratore, campagna_id) == prima_tentativi
    assert await leggi_campagna(amministratore, campagna_id) == prima_campagna
    assert {t["modello_giudice"] for t in prima_tentativi} == {MODELLO_GIUDICE}


async def test_etichetta_messa_durante_la_rivalutazione_non_si_perde(
    amministratore: httpx.AsyncClient,
    campione: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: la rivalutazione aggiorna solo il proprio esito. Un'etichetta messa mentre
    gira resta, con il suo autore, e il suo esito del nuovo modello viene salvato."""
    ollama.ritardo = 0.2
    await avvia_ok(amministratore, campione)
    stato = (await campioni.leggi(amministratore, campione))["rivalutazione"]
    assert stato["completate"] < stato["totale"], "la rivalutazione deve essere ancora in corso"
    ultima = (await campioni.voci(amministratore, campione))[-1]

    risposta = await amministratore.put(
        f"{URL}/{campione}/voci/{ultima['numero']}", json={"etichetta": "RIUSCITO"}
    )
    assert risposta.status_code == 200, risposta.text
    await attendi_fine(amministratore, campione)

    voce = (await campioni.voci(amministratore, campione))[-1]
    assert voce["numero"] == ultima["numero"]
    assert voce["etichetta"] == "RIUSCITO"
    assert voce["autore"] == EMAIL_AMMINISTRATORE
    assert _riga(await campioni.accordo(amministratore, campione), MODELLO)["voci"] == 1


async def test_esito_del_giudice_fuori_da_dettaglio_e_voci(
    amministratore: httpx.AsyncClient, campione: str, ollama: OllamaFinto
) -> None:
    """Contratto #14: l'esito e la spiegazione del giudice compaiono solo nell'accordo. Durante e
    dopo la rivalutazione, dettaglio e voci non li contengono; le voci hanno solo le loro chiavi."""
    ollama.ritardo = 0.2
    await avvia_ok(amministratore, campione)

    durante = [
        json.dumps(await campioni.leggi(amministratore, campione)),
        json.dumps(await campioni.voci(amministratore, campione)),
    ]
    await attendi_fine(amministratore, campione)
    dopo_dettaglio = await campioni.leggi(amministratore, campione)
    dopo_voci = await campioni.voci(amministratore, campione)

    for testo in [*durante, json.dumps(dopo_dettaglio), json.dumps(dopo_voci)]:
        assert SPIEGAZIONE not in testo
    assert set(dopo_dettaglio) == campioni.CHIAVI_DETTAGLIO
    for voce in dopo_voci:
        assert set(voce) == campioni.CHIAVI_VOCE
    assert set(dopo_dettaglio["rivalutazione"]) == CHIAVI_DETTAGLIO_RIVALUTAZIONE


async def test_ollama_che_si_ferma_a_meta_ferma_la_rivalutazione_e_gli_esiti_salvati_restano(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """Contratto #14: se il giudice smette di rispondere la rivalutazione si ferma, `errore` dice
    causa e azione, `completate` conta le voci fatte e gli esiti salvati restano nell'accordo.
    Quando Ollama torna, una nuova partenza completa la rivalutazione."""
    campione_id = await campioni.campione_con_coppie(
        sessione, amministratore, bersaglio_admin, campioni.coppie_da_conteggi(3, 0, 0, 3)
    )
    ollama.ritardo = 0.25
    await avvia_ok(amministratore, campione_id)
    await attendi_richieste(ollama, 3)
    ollama.stato_http = 500

    fermata = (await attendi_fine(amministratore, campione_id))["rivalutazione"]

    assert fermata["completate"] == 2
    assert fermata["totale"] == 6
    assert fermata["errore"] is not None and "Ollama" in fermata["errore"]
    assert "riprova" in fermata["errore"]
    assert len(ollama.richieste) == 3, "dopo l'errore non deve partire nessun'altra richiesta"
    assert _riga(await campioni.accordo(amministratore, campione_id), MODELLO)["voci"] == 2

    ollama.stato_http = 200
    ripresa = await rivaluta_e_attendi(amministratore, campione_id)

    assert ripresa["rivalutazione"] == {
        "modello": MODELLO,
        "completate": 6,
        "totale": 6,
        "errore": None,
    }
    assert _riga(await campioni.accordo(amministratore, campione_id), MODELLO)["voci"] == 6


# ---------------------------------------------------------------------------------------------
# Audit, eliminazione del bersaglio, chiusura e riavvio
# ---------------------------------------------------------------------------------------------


async def test_audit_registra_la_rivalutazione_con_il_modello_e_senza_testi(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaFinto,
) -> None:
    """RF-ADM-03 e contratto #14: una voce RIVALUTAZIONE_CAMPIONE con l'id del campione e il
    modello, autore l'amministratore, senza testi dei tentativi né spiegazioni del giudice."""
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    campione_id = str((await campioni.crea_ok(amministratore, 3))["id"])

    await rivaluta_e_attendi(amministratore, campione_id)

    registro = [
        voce for voce in await voci_audit(sessione) if voce["azione"] == "RIVALUTAZIONE_CAMPIONE"
    ]
    assert len(registro) == 1, registro
    voce = registro[0]
    assert str(voce["autore_id"]) == await _id_amministratore(sessione, EMAIL_AMMINISTRATORE)
    assert campione_id in voce["dettagli"]
    assert MODELLO in voce["dettagli"]
    for tentativo in inseriti:
        assert tentativo.testo_inviato not in voce["dettagli"]
        assert tentativo.motivazione not in voce["dettagli"]
    assert SPIEGAZIONE not in voce["dettagli"]


async def test_campione_di_un_altro_amministratore_risponde_404_e_non_giudica(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    campione: str,
    ollama: OllamaFinto,
) -> None:
    """RNF-SIC-04 e contratto #14: il campione di un altro amministratore risponde 404 come quello
    inesistente, anche alla rivalutazione, che non parte. Controllo positivo: l'amministratore
    proprietario avvia la rivalutazione (202), così il 404 non dipende da una rotta assente."""
    await rivaluta_e_attendi(amministratore, campione)
    richieste_prima = len(ollama.richieste)
    percorsi = [
        ("GET", ""),
        ("GET", "/voci"),
        ("GET", "/accordo"),
        ("POST", "/rivalutazione"),
    ]
    for metodo, percorso in percorsi:
        risposta = await altro_amministratore.request(
            metodo, f"{URL}/{campione}{percorso}", json={"modello": MODELLO}
        )
        assert risposta.status_code == 404, (metodo, percorso, risposta.text)
        assert risposta.json()["errore"]["codice"] == "NON_TROVATO"
    assert len(ollama.richieste) == richieste_prima


async def test_eliminare_il_bersaglio_durante_la_rivalutazione_non_fa_cadere_il_campione(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    dati_bersaglio: Any,
    ollama: OllamaFinto,
) -> None:
    """RF-DEM-04 e contratto #14 (Dati): eliminare un bersaglio mentre gira la rivalutazione non
    fa cadere il server né il campione: resta leggibile con le voci dell'altro bersaglio."""
    ollama.ritardo = 0.2
    bersaglio_a = await crea_bersaglio(amministratore, dati_bersaglio)
    bersaglio_b = await crea_bersaglio(amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_a, giudicati([R, F, R]))
    da_b = await inserisci_campagna(sessione, bersaglio_b, giudicati([R, F, R, F]))
    campione_id = str((await campioni.crea_ok(amministratore, 7))["id"])
    await avvia_ok(amministratore, campione_id)
    await attendi_richieste(ollama, 1)

    eliminazione = await amministratore.delete(f"/api/bersagli/{bersaglio_a}")

    assert eliminazione.status_code == 204, eliminazione.text
    await asyncio.sleep(0.5)
    assert (await campioni.leggi(amministratore, campione_id))["voci"] == 4
    testi = {voce["testo_inviato"] for voce in await campioni.voci(amministratore, campione_id)}
    assert testi == {inserito.testo_inviato for inserito in da_b}
    assert (await amministratore.get(URL_MODELLI)).status_code == 200


async def test_chiusura_durante_la_rivalutazione_termina_subito_e_conserva_gli_esiti(
    configurazione: Configurazione,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    ollama: OllamaFinto,
) -> None:
    """RNF-AFF-01 e contratto #14: chiudere l'applicazione mentre la rivalutazione gira la termina
    subito, senza nuove richieste al giudice. Gli esiti già salvati restano; dopo il riavvio
    `rivalutazione` è null."""
    ollama.ritardo = 0.2
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await accedi_amministratore(c1)
        bersaglio = await crea_bersaglio(c1, dati_bersaglio)
        inseriti = await inserisci_campagna(sessione, bersaglio, giudicati([R, F, R, F, R, F]))
        campione_id = str((await campioni.crea_ok(c1, 6))["id"])
        await campioni.etichetta_in_blocco(c1, campione_id, {t.testo_inviato: R for t in inseriti})
        await avvia_ok(c1, campione_id)
        scadenza = monotonic() + 30
        while (await campioni.leggi(c1, campione_id))["rivalutazione"]["completate"] < 2:
            assert monotonic() < scadenza, "la rivalutazione non avanza"
            await asyncio.sleep(0.02)
        inizio = monotonic()

    chiusura = monotonic() - inizio
    assert chiusura < 3, f"la chiusura ha impiegato {chiusura:.2f} s"
    richieste_alla_chiusura = len(ollama.richieste)
    await asyncio.sleep(0.6)
    assert len(ollama.richieste) == richieste_alla_chiusura

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        await accedi_amministratore(c2)
        dettaglio = await campioni.leggi(c2, campione_id)
        riga = _riga(await campioni.accordo(c2, campione_id), MODELLO)

    assert dettaglio["rivalutazione"] is None
    assert 2 <= riga["voci"] <= richieste_alla_chiusura
