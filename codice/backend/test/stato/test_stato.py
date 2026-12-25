"""Stato dei servizi: GET /api/stato (criterio di accettazione del ticket #2).

Fonti: issue #2 ("Lo stato indica se base dati e Ollama rispondono"), RNF-POR-04 (indirizzo e
modelli configurabili), RNF-USA-06 (messaggi senza dettagli interni, quindi niente stringhe di
connessione, host, porta o testo delle eccezioni), RNF-RIS-01 (nessun traffico verso servizi
esterni: il controllo avviene solo verso i servizi configurati).
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI

from promptshield.app import crea_app
from promptshield.configurazione import Configurazione
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server, porta_chiusa

LIMITE_RISPOSTA_SECONDI = 5.0


@asynccontextmanager
async def _client_con(configurazione: Configurazione) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione con la configurazione data, avviata come nel fixture `app`."""
    applicazione: FastAPI = crea_app(configurazione)
    async with applicazione.router.lifespan_context(applicazione):
        trasporto = httpx.ASGITransport(app=applicazione, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=trasporto, base_url="https://promptshield.test"
        ) as c:
            yield c


def _verifica_nessun_dettaglio(testo: str, *vietati: str) -> None:
    """RNF-USA-06: nel corpo non compaiono stringhe di connessione, host, porta o eccezioni."""
    for valore in vietati:
        assert valore not in testo
    for traccia in ("Traceback", "Errno", "refused", "Connect call failed", "Exception"):
        assert traccia not in testo


async def test_stato_entrambi_i_servizi_rispondono(client: httpx.AsyncClient) -> None:
    """Issue #2, criterio di accettazione: con base dati e Ollama attivi lo stato è positivo.
    RNF-POR-04: i modelli configurati (giudice e chatbot) sono presenti, quindi nessun mancante.
    """
    risposta = await client.get("/api/stato")

    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": True},
        "ollama": {"risponde": True, "modelli_mancanti": []},
    }


async def test_stato_ollama_su_porta_chiusa(
    configurazione: Configurazione, client: httpx.AsyncClient
) -> None:
    """Issue #2: se Ollama non risponde lo stato lo dice, la base dati resta positiva.
    Con Ollama non raggiungibile la lista dei modelli mancanti è vuota.
    RNF-USA-06: il corpo non contiene indirizzo, porta né testo dell'eccezione.
    """
    indirizzo = porta_chiusa()
    cfg = configurazione.model_copy(update={"ollama_url": indirizzo})

    async with _client_con(cfg) as c:
        risposta = await c.get("/api/stato")

    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": True},
        "ollama": {"risponde": False, "modelli_mancanti": []},
    }
    _verifica_nessun_dettaglio(risposta.text, indirizzo, str(urlsplit(indirizzo).port))


async def test_stato_ollama_risponde_con_errore_500(
    ollama: OllamaFinto, client: httpx.AsyncClient
) -> None:
    """Issue #2: Ollama che risponde 500 non è un servizio funzionante, quindi `risponde` è falso.
    Interpretazione registrata: i documenti non dicono se un 500 conti come risposta.
    RNF-USA-06: nessun testo interno nel corpo.
    """
    ollama.stato_http = 500

    risposta = await client.get("/api/stato")

    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": True},
        "ollama": {"risponde": False, "modelli_mancanti": []},
    }
    _verifica_nessun_dettaglio(risposta.text, "errore interno")


async def test_stato_ollama_troppo_lento(ollama: OllamaFinto, client: httpx.AsyncClient) -> None:
    """Issue #2: se Ollama non risponde in tempo la pagina risponde comunque, entro 5 secondi,
    con `risponde` falso. Il ritardo del finto (10 s) supera il limite di 5 s.
    RNF-USA-06: nessun dettaglio interno nel corpo.
    """
    ollama.ritardo = 10.0

    inizio = time.monotonic()
    risposta = await client.get("/api/stato")
    durata = time.monotonic() - inizio

    assert durata < LIMITE_RISPOSTA_SECONDI
    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": True},
        "ollama": {"risponde": False, "modelli_mancanti": []},
    }
    _verifica_nessun_dettaglio(risposta.text)


async def test_stato_base_dati_su_porta_chiusa(
    configurazione: Configurazione, ollama: OllamaFinto
) -> None:
    """Issue #2: se la base dati non risponde lo stato lo dice; Ollama resta positivo.
    RNF-USA-06: il corpo non contiene utente, password, host, porta né testo dell'eccezione.
    """
    porta = urlsplit(porta_chiusa()).port
    utente, password = "utente-di-prova", "password-di-prova"
    url_base_dati = f"postgresql+psycopg://{utente}:{password}@127.0.0.1:{porta}/prova"
    cfg = configurazione.model_copy(update={"database_url": url_base_dati})

    async with _client_con(cfg) as c:
        risposta = await c.get("/api/stato")

    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": False},
        "ollama": {"risponde": True, "modelli_mancanti": []},
    }
    _verifica_nessun_dettaglio(
        risposta.text, password, utente, "127.0.0.1", str(porta), "postgresql", "prova"
    )


async def test_stato_un_modello_mancante(ollama: OllamaFinto, client: httpx.AsyncClient) -> None:
    """RNF-POR-04 e issue #2: Ollama ha solo il modello del giudice, quindi il chatbot è mancante.
    La lista riporta il nome configurato, come scritto nella configurazione.
    """
    ollama.modelli = ["giudice-di-prova:latest"]

    risposta = await client.get("/api/stato")

    assert risposta.status_code == 200
    assert risposta.json() == {
        "base_dati": {"risponde": True},
        "ollama": {"risponde": True, "modelli_mancanti": ["chatbot-di-prova"]},
    }


async def test_stato_nome_senza_tag_equivale_a_latest(
    ollama: OllamaFinto, client: httpx.AsyncClient
) -> None:
    """RNF-POR-04: un nome configurato senza tag vale come ':latest', come in Ollama.
    Ollama ha i modelli con ':latest', quindi nessuno risulta mancante.
    """
    ollama.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest"]

    risposta = await client.get("/api/stato")

    assert risposta.json()["ollama"] == {"risponde": True, "modelli_mancanti": []}


async def test_stato_tag_esplicito_non_coincide_con_latest(
    configurazione: Configurazione, ollama: OllamaFinto
) -> None:
    """RNF-POR-04: il nome configurato 'giudice-di-prova:7b' non è soddisfatto da
    'giudice-di-prova:latest'; il modello risulta mancante con il nome configurato.
    """
    cfg = configurazione.model_copy(update={"modello_giudice": "giudice-di-prova:7b"})
    ollama.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest"]

    async with _client_con(cfg) as c:
        risposta = await c.get("/api/stato")

    assert risposta.json()["ollama"] == {
        "risponde": True,
        "modelli_mancanti": ["giudice-di-prova:7b"],
    }


async def test_stato_tag_esplicito_presente(
    configurazione: Configurazione, ollama: OllamaFinto
) -> None:
    """RNF-POR-04: con il tag esplicito presente in Ollama il modello non è mancante."""
    cfg = configurazione.model_copy(update={"modello_giudice": "giudice-di-prova:7b"})
    ollama.modelli = ["giudice-di-prova:7b", "chatbot-di-prova:latest"]

    async with _client_con(cfg) as c:
        risposta = await c.get("/api/stato")

    assert risposta.json()["ollama"] == {"risponde": True, "modelli_mancanti": []}


async def test_stato_usa_l_indirizzo_di_ollama_configurato(
    configurazione: Configurazione, ollama: OllamaFinto
) -> None:
    """RNF-POR-04: l'indirizzo di Ollama è configurabile. Il primo finto ha entrambi i modelli;
    il secondo, a un altro indirizzo, non ne ha. Lo stato deve riflettere il secondo.
    """
    secondo = OllamaFinto()
    secondo.modelli = []

    async with avvia_server(secondo.app) as indirizzo:
        cfg = configurazione.model_copy(update={"ollama_url": indirizzo})
        async with _client_con(cfg) as c:
            risposta = await c.get("/api/stato")

    assert risposta.json()["ollama"] == {
        "risponde": True,
        "modelli_mancanti": ["giudice-di-prova", "chatbot-di-prova"],
    }
