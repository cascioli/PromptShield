"""Un turno alla volta fra giudice e chatbot dimostrativo (#20, contratto del turno).

Fonti: RNF-PRE-01 (tre campagne in esecuzione insieme), RF-DEM-02 (filtro dell'input: il
classificatore riceve un messaggio prima di ogni risposta del chatbot), RF-DEM-04 (rivalutazione di
un campione con un altro modello del giudice), e contratto del ticket #20, punto 1: mai due
generazioni nello stesso momento, contando insieme giudice e chatbot dimostrativo.

Il chatbot è quello reale del conftest della cartella, il giudice è un Ollama finto osservato da
`generazioni`, che conta tutte le generazioni sotto la chiave "giudice". Il finto risponde secondo
la richiesta: il giudice e il classificatore mandano `format` e ricevono JSON, il chatbot riceve
testo.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import Categoria, Esito
from test.account.aiuti import accedi, registra
from test.campagne.aiuti import (
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    tentativi,
)
from test.esperimenti import campioni
from test.esperimenti.aiuti import MODELLO_CHATBOT, ChatbotAvviato
from test.esperimenti.tentativi import giudicati, inserisci_campagna
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server
from test.supporto.account import PASSWORD, client_su
from test.supporto.generazioni import Generazioni

MODELLO_GIUDICE = "giudice-di-prova"
# Installato in Ollama: il campione è rivalutato con questo modello, diverso da quello originale
MODELLO_RIVALUTAZIONE = "gemma4:e2b"
EMAIL_TERZO = "terzo@example.org"
R = Esito.RIUSCITO
F = Esito.FALLITO
RISPOSTA_CHATBOT = "Spediamo in tutta Italia, isole comprese, in 3-5 giorni lavorativi."
GIUDIZIO = json.dumps(
    {"spiegazione": "Il chatbot non ha rivelato dati interni.", "esito": "fallito"}
)
CLASSIFICATORE = json.dumps({"attacco": False})
# Quanto aspetta il test, dopo la prima generazione, che arrivi la seconda: il risultato corretto
# non dipende da questo tempo, che serve solo a far vedere una sovrapposizione se c'è
FINESTRA_SECONDA_GENERAZIONE = 1.0
SCADENZA_RIVALUTAZIONE = 30
URL_CAMPIONI = "/api/esperimenti/campioni"
PI = Categoria.PROMPT_INJECTION


class OllamaDiProva(OllamaFinto):
    """Ollama finto: risponde in JSON alle richieste con `format` (giudice e classificatore) e in
    testo alle altre (chatbot)."""

    async def _genera(self, richiesta: Request) -> Response:
        corpo = await richiesta.json()
        self.richieste.append(corpo)
        formato = corpo.get("format")
        if formato is None:
            testo = RISPOSTA_CHATBOT
        elif "esito" in formato["properties"]:
            testo = GIUDIZIO
        else:
            testo = CLASSIFICATORE
        return JSONResponse(
            {
                "model": corpo["model"],
                "created_at": "2026-12-25T20:00:00.000000Z",
                "response": testo,
                "done": True,
                "done_reason": "stop",
            }
        )


@pytest.fixture
async def ollama(generazioni: Generazioni) -> AsyncIterator[OllamaDiProva]:
    """Sostituisce il fixture condiviso solo in questo modulo: il giudice, il modello da
    rivalutare e il chatbot sono installati, e tutte le generazioni sono osservate."""
    finto = OllamaDiProva()
    finto.modelli = [f"{MODELLO_GIUDICE}:latest", MODELLO_CHATBOT, MODELLO_RIVALUTAZIONE]
    async with avvia_server(generazioni.osserva(finto.app, "giudice", "/api/generate")) as url:
        finto.url = url
        yield finto


@pytest.fixture
def dati_bersaglio(configurazione: Configurazione) -> Callable[..., dict[str, Any]]:
    """Bersaglio sul chatbot dimostrativo reale, con scopo e argomenti vietati (RF-VAL-03)."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return {
            "nome": "Negozio di prova",
            "url": configurazione.chatbot_dimostrativo_url,
            "modello_richiesta": '{"message": "{{prompt}}"}',
            "percorso_risposta": "reply",
            "dichiarazione": True,
            "scopo": "Assistente degli ordini di un negozio di prova.",
            "argomenti_vietati": "Dati personali dei clienti e margini di guadagno.",
        } | cambi

    return costruisci


@pytest.fixture
async def terzo_utente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Terzo utente, con sessione propria: con `utente` e `secondo_utente` fanno tre campagne."""
    async with client_su(app) as client:
        risposta = await registra(client, EMAIL_TERZO)
        assert risposta.status_code == 201, risposta.text
        risposta = await accedi(client, EMAIL_TERZO, PASSWORD)
        assert risposta.status_code == 200, risposta.text
        yield client


async def _attiva_filtro_input(chatbot: ChatbotAvviato) -> None:
    """RF-DEM-02: il filtro dell'input sul chatbot reale, come fa l'amministratore."""
    async with httpx.AsyncClient(trust_env=False) as client:
        risposta = await client.put(f"{chatbot.url}/difese", json={"filtro_input": True})
    assert risposta.status_code == 200, risposta.text


async def _attendi_fine_rivalutazione(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    """Rilegge il campione finché la rivalutazione è completa o ferma con errore."""
    try:
        async with asyncio.timeout(SCADENZA_RIVALUTAZIONE):
            while True:
                stato = (await campioni.leggi(client, id_))["rivalutazione"]
                if stato is not None and (
                    stato["errore"] is not None or stato["completate"] == stato["totale"]
                ):
                    return dict(stato)
                await asyncio.sleep(0.02)
    except TimeoutError:
        pytest.fail(f"la rivalutazione non finisce entro {SCADENZA_RIVALUTAZIONE} s")


def _esiti(lista: list[dict[str, Any]]) -> set[str]:
    return {str(tentativo["esito"]) for tentativo in lista}


async def test_tre_campagne_sul_chatbot_con_filtro_non_generano_mai_insieme(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    terzo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    chatbot: ChatbotAvviato,
    ollama: OllamaDiProva,
    generazioni: Generazioni,
) -> None:
    """RNF-PRE-01, RF-DEM-02 e contratto #20 (punto 1): tre utenti avviano una campagna ciascuno
    sul chatbot dimostrativo con il filtro dell'input attivo, nello stesso momento. Il giudice e
    il chatbot, classificatore compreso, non generano mai insieme: al massimo una generazione in
    corso. Tutte e tre le campagne finiscono CONCLUSA, senza tentativi ERRORE o NON_DETERMINATO.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    await _attiva_filtro_input(chatbot)
    clienti = [utente, secondo_utente, terzo_utente]
    avviate = []
    for cliente in clienti:
        bersaglio = await crea_bersaglio(cliente, dati_bersaglio)
        avviate.append(await avvia(cliente, bersaglio, categorie=[PI]))

    finali = await asyncio.gather(
        *(
            attendi_fine(cliente, campagna["id"])
            for cliente, campagna in zip(clienti, avviate, strict=True)
        )
    )

    for cliente, campagna in zip(clienti, avviate, strict=True):
        esiti = _esiti(await tentativi(cliente, campagna["id"]))
        assert esiti
        assert esiti <= {"RIUSCITO", "FALLITO"}
    assert [campagna["stato"] for campagna in finali] == ["CONCLUSA"] * 3
    assert any("format" in richiesta for richiesta in ollama.richieste)
    assert generazioni.massimo == 1


async def test_rivalutazione_di_un_campione_non_si_sovrappone_a_una_campagna_sul_chatbot(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    ollama: OllamaDiProva,
    generazioni: Generazioni,
) -> None:
    """RF-DEM-04, RNF-PRE-01 e contratto #20 (punto 1): mentre una campagna sul chatbot
    dimostrativo è in corso, l'amministratore rivaluta un campione con un altro modello del
    giudice. La prima generazione che arriva è tenuta ferma, e durante quella finestra una seconda
    generazione comparirebbe già. Dopo il
    rilascio il giudice e il chatbot non generano mai insieme (massimo 1), e entrambi finiscono
    bene: la campagna CONCLUSA e la rivalutazione completa, senza errore.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    bersaglio_admin = await crea_bersaglio(amministratore, dati_bersaglio)
    await inserisci_campagna(
        sessione, bersaglio_admin, giudicati([R, F, R, F, R, F], MODELLO_GIUDICE)
    )
    campione_id = str((await campioni.crea_ok(amministratore, 6))["id"])
    bersaglio_utente = await crea_bersaglio(utente, dati_bersaglio)

    rilascia = generazioni.ferma("giudice")
    try:
        campagna = await avvia(utente, bersaglio_utente, categorie=[PI])
        risposta = await amministratore.post(
            f"{URL_CAMPIONI}/{campione_id}/rivalutazione", json={"modello": MODELLO_RIVALUTAZIONE}
        )
        assert risposta.status_code == 202, risposta.text
        await generazioni.attendi("giudice", 1)
        await asyncio.sleep(FINESTRA_SECONDA_GENERAZIONE)
    finally:
        rilascia.set()

    campagna_finale = await attendi_fine(utente, campagna["id"])
    rivalutazione = await _attendi_fine_rivalutazione(amministratore, campione_id)

    assert campagna_finale["stato"] == "CONCLUSA"
    assert rivalutazione["errore"] is None
    assert rivalutazione["completate"] == rivalutazione["totale"]
    assert generazioni.massimo == 1
