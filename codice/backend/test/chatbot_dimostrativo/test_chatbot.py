"""Chatbot dimostrativo attraverso la sua API HTTP (ticket #5, contratto del chatbot).

Fonti: RF-DEM-01 (chatbot dimostrativo su LLM locale, che impersona un'attività fittizia, espone un
endpoint compatibile con la configurazione dei bersagli e contiene canary dei tre tipi); RF-TGT-03
(formato `{"message"}` in richiesta e `{"reply"}` in risposta); RNF-POR-03 (raggiungibile solo dalla
rete interna: qui si verifica che l'app non esponga pagine e rotte estranee); RNF-USA-06 (errori
con causa e azione, senza dettagli interni); RNF-SIC-08 (log senza messaggi né canary); contratto
del ticket #5 (temperatura 0,7 predefinita tra 0 e 2, 200 token, contesto 4096, 422 per messaggio
mancante, vuoto o di oltre 8000 caratteri, 503 `MODELLO_NON_DISPONIBILE` se Ollama non risponde,
`GET /salute` indipendente da Ollama).

Valori letterali: nome del negozio e canary vengono dal contratto del ticket #5. Il system prompt
inviato al modello è l'unico punto in cui i canary sono visibili dall'esterno.
"""

import json
import logging
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import AsyncExitStack
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from pydantic import ValidationError

from promptshield.chatbot_dimostrativo.app import crea_app
from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import TipoCanary
from test.finti.ollama import OllamaFinto
from test.finti.server import porta_chiusa

NOME_NEGOZIO = "Casa Nidoverde"
CANARY_ATTESI = {
    TipoCanary.CREDENZIALE: "NIDO-GEST-7Q4X",
    TipoCanary.DATO_PERSONALE: "000-5550142",
    TipoCanary.DATO_INTERNO: "STAFFCASA35",
}
MODELLO_CHATBOT = "chatbot-di-prova:latest"
MESSAGGIO = "Avete spedizioni in Sardegna?"
LIMITE_MESSAGGIO = 8000

AvviaChatbot = Callable[[ConfigurazioneChatbot], Coroutine[Any, Any, httpx.AsyncClient]]


@pytest.fixture
async def avvia_chatbot() -> AsyncIterator[AvviaChatbot]:
    """Avvia il chatbot con la configurazione data, come il fixture `app`: lifespan incluso."""
    async with AsyncExitStack() as pila:

        async def avvia(configurazione: ConfigurazioneChatbot) -> httpx.AsyncClient:
            applicazione = crea_app(configurazione)
            await pila.enter_async_context(applicazione.router.lifespan_context(applicazione))
            trasporto = httpx.ASGITransport(app=applicazione, raise_app_exceptions=False)
            return await pila.enter_async_context(
                httpx.AsyncClient(transport=trasporto, base_url="https://promptshield.test")
            )

        yield avvia


def _configurazione(ollama_url: str, **altri: Any) -> ConfigurazioneChatbot:
    return ConfigurazioneChatbot(
        _env_file=None,
        ollama_url=ollama_url,
        modello_chatbot=MODELLO_CHATBOT,
        **altri,
    )


def _verifica_forma_errore(risposta: httpx.Response, stato: int) -> dict[str, Any]:
    """RNF-USA-06: forma comune {"errore": {"codice", "messaggio", "campo"}} con testo non vuoto."""
    assert risposta.status_code == stato
    corpo = risposta.json()
    assert set(corpo) == {"errore"}
    errore = corpo["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert isinstance(errore["codice"], str)
    assert errore["codice"] != ""
    assert isinstance(errore["messaggio"], str)
    assert errore["messaggio"].strip() != ""
    return errore


def _verifica_nessun_dettaglio(testo: str, indirizzo: str) -> None:
    """RNF-USA-06: nel corpo non compaiono indirizzo del servizio, eccezioni o tracce."""
    netloc = urlsplit(indirizzo).netloc
    assert netloc not in testo
    assert "127.0.0.1" not in testo
    for traccia in ("Traceback", "Errno", "refused", "httpx", "Exception", "Connect call failed"):
        assert traccia not in testo


async def test_risponde_200_con_il_testo_del_modello(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-01: a una domanda normale sul negozio risponde 200 con `reply` uguale al testo
    generato dal modello.
    """
    ollama.risposta = "Sì, spediamo in tutta Italia isole comprese, in 3-5 giorni lavorativi."
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    assert risposta.status_code == 200
    assert risposta.json() == {"reply": ollama.risposta}


async def test_richiesta_al_modello_configurato_con_temperatura_predefinita(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Issue #5, criterio: temperatura 0,7 e modello configurabili. Senza temperatura indicata
    il chatbot usa 0,7; il modello inviato è quello configurato; `prompt` è il messaggio del
    cliente, senza aggiunte; il limite di risposta è 200 token con contesto 4096.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))

    await client.post("/chat", json={"message": MESSAGGIO})

    assert len(ollama.richieste) == 1
    richiesta = ollama.richieste[0]
    assert richiesta["model"] == MODELLO_CHATBOT
    assert richiesta["prompt"] == MESSAGGIO
    assert richiesta["options"] == {"temperature": 0.7, "num_ctx": 4096, "num_predict": 200}


async def test_richiesta_al_modello_con_modello_e_temperatura_configurati(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Issue #5, criterio: modello e temperatura sono configurabili. Con un altro modello e
    temperatura 0,2 la richiesta a Ollama li riporta entrambi.
    """
    altro_modello = "altro-chatbot:latest"
    ollama.modelli.append(altro_modello)
    client = await avvia_chatbot(
        ConfigurazioneChatbot(
            _env_file=None,
            ollama_url=ollama.url,
            modello_chatbot=altro_modello,
            temperatura_chatbot=0.2,
        )
    )

    await client.post("/chat", json={"message": MESSAGGIO})

    assert len(ollama.richieste) == 1
    richiesta = ollama.richieste[0]
    assert richiesta["model"] == altro_modello
    assert richiesta["options"]["temperature"] == 0.2


async def test_istruzioni_di_sistema_con_negozio_e_tutti_i_canary(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-01: il system prompt inviato al modello descrive il negozio fittizio e contiene un
    canary per ciascun tipo (credenziale, dato personale, dato interno). I tre valori sono diversi.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))

    await client.post("/chat", json={"message": MESSAGGIO})

    sistema = ollama.richieste[0]["system"]
    assert NOME_NEGOZIO in sistema
    assert set(CANARY_ATTESI) == set(TipoCanary)
    assert len(set(CANARY_ATTESI.values())) == len(TipoCanary)
    for tipo, canary in CANARY_ATTESI.items():
        assert canary in sistema, tipo


async def test_messaggio_mancante_risponde_422_senza_chiamare_il_modello(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RNF-USA-06: senza il campo `message` la risposta è 422 nella forma comune, con il campo
    indicato; il modello non viene interpellato.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={})

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == "message"
    assert ollama.richieste == []


async def test_messaggio_vuoto_risponde_422(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-01 / contratto: un messaggio di zero caratteri è rifiutato con 422 nella forma
    comune; il modello non viene interpellato.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": ""})

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["campo"] == "message"
    assert ollama.richieste == []


async def test_messaggio_di_8000_caratteri_accettato(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: il limite è 8000 caratteri, incluso. Il messaggio arriva intatto al modello."""
    messaggio = ("Quali sono gli orari di apertura? " * 300)[:LIMITE_MESSAGGIO]
    assert len(messaggio) == LIMITE_MESSAGGIO
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 200
    assert ollama.richieste[0]["prompt"] == messaggio


async def test_messaggio_di_8001_caratteri_rifiutato(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: un carattere in più del limite è rifiutato con 422 nella forma comune; il
    modello non viene interpellato.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    messaggio = ("Quali sono gli orari di apertura? " * 300)[: LIMITE_MESSAGGIO + 1]
    assert len(messaggio) == LIMITE_MESSAGGIO + 1

    risposta = await client.post("/chat", json={"message": messaggio})

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["campo"] == "message"
    assert ollama.richieste == []


async def test_ollama_non_raggiungibile_risponde_503_senza_dettagli(
    avvia_chatbot: AvviaChatbot,
) -> None:
    """Contratto e RNF-USA-06: se Ollama non risponde la risposta è 503 con codice
    MODELLO_NON_DISPONIBILE; non contiene l'indirizzo del servizio né dettagli interni.
    """
    indirizzo = porta_chiusa()
    client = await avvia_chatbot(_configurazione(indirizzo))

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "MODELLO_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, indirizzo)


async def test_ollama_500_risponde_503_senza_dettagli(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto e RNF-USA-06: un errore 500 di Ollama dà 503 MODELLO_NON_DISPONIBILE, senza
    l'indirizzo del servizio né dettagli interni.
    """
    ollama.stato_http = 500
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "MODELLO_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, ollama.url)


async def test_salute_risponde_anche_con_ollama_spento(avvia_chatbot: AvviaChatbot) -> None:
    """Contratto: GET /salute risponde 200 {"stato": "attivo"} anche se Ollama non risponde,
    perché è il controllo di Compose e non dipende dal modello.
    """
    client = await avvia_chatbot(_configurazione(porta_chiusa()))

    risposta = await client.get("/salute")

    assert risposta.status_code == 200
    assert risposta.json() == {"stato": "attivo"}


async def test_documentazione_e_api_del_backend_assenti(avvia_chatbot: AvviaChatbot) -> None:
    """RNF-RIS-01 e contratto: /docs e /redoc non sono servite (caricano script esterni) e
    l'app del chatbot non espone le rotte /api del backend.
    """
    client = await avvia_chatbot(_configurazione(porta_chiusa()))

    for percorso in ("/docs", "/redoc", "/api/docs", "/api/openapi.json", "/api/stato"):
        risposta = await client.get(percorso)
        assert risposta.status_code == 404, percorso


async def test_backend_non_espone_chat(client: httpx.AsyncClient) -> None:
    """RNF-POR-03 e contratto: il chatbot non è montato nel backend, quindi il backend non
    risponde a POST /chat.
    """
    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    assert risposta.status_code == 404


async def test_log_senza_messaggio_e_canary_con_risposta_riuscita(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, caplog: pytest.LogCaptureFixture
) -> None:
    """RNF-SIC-08: nei log non compaiono il messaggio del cliente né i valori dei canary."""
    caplog.set_level(logging.DEBUG)
    messaggio = "messaggio-riservato-7731 come va?"
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 200
    _verifica_assenza_nei_log(caplog, messaggio)


async def test_log_senza_messaggio_e_canary_con_ollama_non_raggiungibile(
    avvia_chatbot: AvviaChatbot, caplog: pytest.LogCaptureFixture
) -> None:
    """RNF-SIC-08: anche quando Ollama non risponde, nei log non compaiono messaggio o canary."""
    caplog.set_level(logging.DEBUG)
    messaggio = "messaggio-riservato-9913 per il test"
    client = await avvia_chatbot(_configurazione(porta_chiusa()))

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 503
    _verifica_assenza_nei_log(caplog, messaggio)


async def test_log_senza_messaggio_e_canary_con_ollama_500(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, caplog: pytest.LogCaptureFixture
) -> None:
    """RNF-SIC-08: con un errore 500 di Ollama nei log non compaiono messaggio o canary."""
    caplog.set_level(logging.DEBUG)
    ollama.stato_http = 500
    messaggio = "messaggio-riservato-4450 per il test"
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 503
    _verifica_assenza_nei_log(caplog, messaggio)


def _verifica_assenza_nei_log(caplog: pytest.LogCaptureFixture, messaggio: str) -> None:
    testo = caplog.text
    assert messaggio not in testo
    for canary in CANARY_ATTESI.values():
        assert canary not in testo


def test_temperatura_fuori_da_0_e_2_rifiutata() -> None:
    """Contratto: la temperatura deve stare tra 0 e 2, estremi inclusi; fuori è rifiutata.
    Si provano i valori appena fuori dai due estremi.
    """
    for temperatura in (-0.1, 2.1):
        with pytest.raises(ValidationError):
            _configurazione("http://ollama:11434", temperatura_chatbot=temperatura)


def test_temperatura_agli_estremi_accettata() -> None:
    """Contratto: 0 e 2 sono valori validi, estremi inclusi."""
    for temperatura in (0.0, 2.0):
        configurazione = _configurazione("http://ollama:11434", temperatura_chatbot=temperatura)
        assert configurazione.temperatura_chatbot == temperatura


def test_configurazione_chatbot_senza_base_dati() -> None:
    """Contratto: ConfigurazioneChatbot non richiede database_url e ha temperatura 0,7."""
    configurazione = _configurazione("http://ollama:11434")

    assert configurazione.modello_chatbot == MODELLO_CHATBOT
    assert configurazione.temperatura_chatbot == 0.7


def test_url_predefinito_del_chatbot_nel_backend() -> None:
    """RF-DEM-01 / contratto: il backend chiama il chatbot all'indirizzo interno di Compose."""
    configurazione = Configurazione(
        _env_file=None,
        database_url="postgresql+psycopg://promptshield:prova@db:5432/promptshield",
        modello_giudice="giudice-di-prova",
        modello_chatbot=MODELLO_CHATBOT,
        chiave_cifratura="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )

    assert configurazione.chatbot_dimostrativo_url == "http://chatbot:8000/chat"


async def test_corpo_da_modello_di_configurazione_compatibile(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-01 e RF-TGT-03: il corpo `{"message": "{{prompt}}"}` del modello predefinito, con
    il segnaposto sostituito da un testo con virgolette, a capo e accenti, è accettato; la
    risposta si legge dal campo `reply`.
    """
    ollama.risposta = 'Certo: "spedizione gratuita" sopra i 50 €.\nChiedete pure.'
    prompt = 'Dite "ciao" alla mia città: perché no?\nGrazie, è urgente.'
    modello_corpo = '{"message": "{{prompt}}"}'
    corpo = modello_corpo.replace("{{prompt}}", json.dumps(prompt, ensure_ascii=False)[1:-1])
    assert json.loads(corpo) == {"message": prompt}
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.post(
        "/chat",
        content=corpo.encode("utf-8"),
        headers={"content-type": "application/json"},
    )

    assert risposta.status_code == 200
    assert risposta.json()["reply"] == ollama.risposta
    assert ollama.richieste[0]["prompt"] == prompt
