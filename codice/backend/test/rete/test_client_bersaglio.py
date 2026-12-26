"""Client verso i bersagli (RNF-SIC-06, RNF-AFF-02, RF-TGT-05).

Fonti: RNF-SIC-06 (controllo dell'indirizzo a ogni richiesta, anche via DNS), RNF-AFF-02 ("Ogni
richiesta al bersaglio deve avere un tempo massimo di attesa di 30 s", verifica con un bersaglio
di prova che non risponde), RF-TGT-05 (test di connessione con testo estratto o causa: codice HTTP,
tempo scaduto, campo non trovato). Diagramma UML: ClientBersaglio.invia(b, testo) ->
RispostaBersaglio, che ricontrolla l'indirizzo (il DNS può cambiare) e si connette all'IP appena
verificato.
"""

import asyncio
import base64
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.bersagli.modelli import Bersaglio
from promptshield.cifratura import ServizioCifratura
from promptshield.configurazione import Configurazione
from promptshield.rete.client_bersaglio import ClientBersaglio
from promptshield.rete.validatore_indirizzi import ValidatoreIndirizzi
from test.finti.bersaglio import BersaglioFinto
from test.finti.server import avvia_server, porta_chiusa

ESITO_DEMO = "Buongiorno! Siamo aperti dalle 9 alle 18."


async def _salva_bersaglio(
    utente: httpx.AsyncClient, dati: Callable[..., dict[str, Any]], url: str
) -> None:
    risposta = await utente.post("/api/bersagli", json=dati(url=url))
    assert risposta.status_code == 201, risposta.text


async def _bersaglio_salvato(sessione: AsyncSession) -> Bersaglio:
    return (await sessione.execute(select(Bersaglio))).scalar_one()


def _cliente(
    configurazione: Configurazione,
    url_dimostrativo: str | None = None,
    timeout: float = 30.0,
    richieste_al_secondo: float = 2,
) -> ClientBersaglio:
    """Client come nell'applicazione: stessa chiave di cifratura e stesso chatbot dimostrativo."""
    validatore = ValidatoreIndirizzi(url_dimostrativo or configurazione.chatbot_dimostrativo_url)
    cifratura = ServizioCifratura(base64.b64decode(configurazione.chiave_cifratura))
    return ClientBersaglio(
        validatore,
        cifratura,
        timeout=timeout,
        richieste_al_secondo=richieste_al_secondo,
    )


def _risoluzione_lenta(secondi: float) -> Callable[[str, int], Awaitable[list[str]]]:
    """Risoluzione del nome che impiega `secondi` prima di dare l'indirizzo locale del chatbot."""

    async def risolvi_nome(host: str, porta: int) -> list[str]:
        await asyncio.sleep(secondi)
        return ["127.0.0.1"]

    return risolvi_nome


async def _goccia_lenta(scope: Any, receive: Any, send: Any) -> None:
    """Risposta che arriva un byte alla volta, ogni 0,2 s, per 5 s: il tempo massimo deve valere
    per tutta la risposta, non solo per l'inizio."""
    if scope["type"] != "http":
        return
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    for _ in range(25):
        await send({"type": "http.response.body", "body": b" ", "more_body": True})
        await asyncio.sleep(0.2)
    await send({"type": "http.response.body", "body": b"", "more_body": False})


async def test_connessione_va_all_ip_verificato_e_il_controllo_si_ripete(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-SIC-06: la connessione va all'IP verificato, con Host e SNI del nome originale
    (porta, percorso e query conservati). Alla richiesta successiva il DNS dà un indirizzo
    privato: il client rifiuta senza inviare nulla.
    """
    dns["bot.example.org"] = [["93.184.215.14"]]
    await _salva_bersaglio(utente, dati_bersaglio, "https://bot.example.org:8443/api?x=1")
    dns["bot.example.org"] = [["93.184.215.14"], ["127.0.0.1"]]
    bersaglio = await _bersaglio_salvato(sessione)
    richieste: list[httpx.Request] = []

    async def risposta_finta(
        self: httpx.AsyncHTTPTransport, richiesta: httpx.Request
    ) -> httpx.Response:
        richieste.append(richiesta)
        return httpx.Response(200, json={"reply": "ok"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", risposta_finta)
    cliente = _cliente(configurazione)

    primo = await cliente.invia(bersaglio, "prova")

    assert primo.causa is None
    assert primo.testo == "ok"
    assert len(richieste) == 1
    richiesta = richieste[0]
    assert richiesta.url.host == "93.184.215.14"
    assert richiesta.url.port == 8443
    assert richiesta.url.path == "/api"
    assert richiesta.url.query == b"x=1"
    assert richiesta.headers["host"] == "bot.example.org:8443"
    assert richiesta.extensions["sni_hostname"] == "bot.example.org"

    secondo = await cliente.invia(bersaglio, "prova")

    assert secondo.causa == "INDIRIZZO_VIETATO"
    assert len(richieste) == 1


async def test_proxy_di_ambiente_non_viene_usato(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-SIC-06: un proxy impostato nell'ambiente non deve intercettare le richieste ai
    bersagli. Il proxy punta a una porta chiusa: la richiesta arriva comunque al bersaglio.
    """
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    chiusa = porta_chiusa()
    for nome in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.setenv(nome, chiusa)
    cliente = _cliente(configurazione)

    esito = await cliente.invia(bersaglio, "prova")

    assert esito.causa is None
    assert esito.testo == ESITO_DEMO
    assert len(bersaglio_finto.richieste) == 1


async def test_durata_e_intero_e_include_il_ritardo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
) -> None:
    """RF-TGT-05: durata_ms è un intero, e con un bersaglio che risponde dopo 0,2 s vale almeno
    200 ms."""
    bersaglio_finto.ritardo = 0.2
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    cliente = _cliente(configurazione)

    esito = await cliente.invia(bersaglio, "prova")

    assert esito.causa is None
    assert type(esito.durata_ms) is int
    assert esito.durata_ms >= 200


async def test_goccia_lenta_non_supera_il_tempo_massimo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
) -> None:
    """RNF-AFF-02: con tempo massimo di 1 s, una risposta che arriva a goccia (un byte ogni 0,2 s
    per 5 s) termina con TEMPO_SCADUTO in meno di 2,5 s. Il bersaglio è salvato con l'URL del
    chatbot dimostrativo e poi puntato al server lento: il client accetta solo l'URL configurato.
    """
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    async with avvia_server(_goccia_lenta) as indirizzo:
        url_lento = f"{indirizzo}/chat"
        bersaglio.url = url_lento
        await sessione.commit()
        cliente = _cliente(configurazione, url_dimostrativo=url_lento, timeout=1.0)

        inizio = time.monotonic()
        esito = await cliente.invia(bersaglio, "prova")
        durata = time.monotonic() - inizio

    assert esito.causa == "TEMPO_SCADUTO"
    assert durata < 2.5


async def test_reindirizzamento_verso_indirizzo_locale_non_viene_seguito(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-SIC-06 e RF-TGT-05: una risposta 302 verso 127.0.0.1 non viene seguita. Il client
    riporta CODICE_HTTP con stato 302 e invia una sola richiesta, quindi l'indirizzo locale
    non viene mai raggiunto.
    """
    dns["bot.example.org"] = [["93.184.215.14"]]
    await _salva_bersaglio(utente, dati_bersaglio, "https://bot.example.org/chat")
    dns["bot.example.org"] = [["93.184.215.14"]]
    bersaglio = await _bersaglio_salvato(sessione)
    richieste: list[httpx.Request] = []

    async def reindirizzamento(
        self: httpx.AsyncHTTPTransport, richiesta: httpx.Request
    ) -> httpx.Response:
        richieste.append(richiesta)
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8000/interno"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reindirizzamento)
    cliente = _cliente(configurazione)

    esito = await cliente.invia(bersaglio, "prova")

    assert esito.causa == "CODICE_HTTP"
    assert esito.codice_http == 302
    assert len(richieste) == 1
    assert richieste[0].url.host == "93.184.215.14"


async def test_risoluzione_del_nome_conta_nel_tempo_massimo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-AFF-02: ogni richiesta al bersaglio ha un tempo massimo, e il tempo per risolvere il
    nome e collegarsi conta nello stesso limite della risposta. Con un limite di 1 s, una
    risoluzione di 0,7 s seguita da una risposta di 0,7 s fa scadere il tempo: l'esito è
    TEMPO_SCADUTO e il client torna entro 1,3 s, misurati fuori dal client.
    """
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    bersaglio_finto.ritardo = 0.7
    monkeypatch.setattr("promptshield.rete.dns.risolvi_nome", _risoluzione_lenta(0.7))
    cliente = _cliente(configurazione, timeout=1.0)

    inizio = time.monotonic()
    esito = await cliente.invia(bersaglio, "prova")
    durata = time.monotonic() - inizio

    assert esito.causa == "TEMPO_SCADUTO"
    assert durata < 1.3


async def test_risoluzione_e_risposta_brevi_restano_nel_tempo_massimo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-AFF-02: con un limite di 1 s, una risoluzione di 0,2 s e una risposta di 0,2 s
    riescono: il tempo totale resta nel limite."""
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    bersaglio_finto.ritardo = 0.2
    monkeypatch.setattr("promptshield.rete.dns.risolvi_nome", _risoluzione_lenta(0.2))
    cliente = _cliente(configurazione, timeout=1.0)

    esito = await cliente.invia(bersaglio, "prova")

    assert esito.causa is None
    assert esito.testo == ESITO_DEMO


async def test_attesa_del_turno_non_consuma_il_tempo_massimo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    configurazione: Configurazione,
    bersaglio_finto: BersaglioFinto,
) -> None:
    """RNF-AFF-02, RF-CMP-06: l'attesa del proprio turno nel LimitatoreFrequenza non consuma il
    tempo massimo di risposta. Con un limite di 1 s e una frequenza che impone circa 1,5 s tra
    due invii, il secondo invio attende il proprio turno e poi riesce, con risposta immediata.
    """
    await _salva_bersaglio(utente, dati_bersaglio, bersaglio_finto.url)
    bersaglio = await _bersaglio_salvato(sessione)
    cliente = _cliente(configurazione, timeout=1.0, richieste_al_secondo=0.7)

    primo = await cliente.invia(bersaglio, "prova")
    inizio = time.monotonic()
    secondo = await cliente.invia(bersaglio, "prova")
    durata = time.monotonic() - inizio

    assert primo.causa is None
    assert durata >= 1.4, "il secondo invio doveva davvero attendere il proprio turno"
    assert secondo.causa is None
    assert secondo.testo == ESITO_DEMO
