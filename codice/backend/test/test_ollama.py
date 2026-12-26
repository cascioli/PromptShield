"""Client di Ollama: ClientOllama.genera contro l'Ollama finto (ticket #5, contratto del client).

Fonti: RF-DEM-01 (il chatbot dimostrativo usa un LLM locale), RNF-RIS-01 (messaggi e risposte non
escono verso servizi esterni: il client parla solo con l'indirizzo configurato), contratto del
ticket #5 (POST /api/generate con `model`, `prompt`, `stream: false`, `think: false`,
`keep_alive: "30m"`, `options: {temperature, num_ctx: 4096}`, con `system` e `format` solo se
indicati, `num_predict` dentro `options`; restituisce il campo `response`; qualunque errore diventa
OllamaNonRaggiungibile).
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from promptshield.ollama import ClientOllama, OllamaNonRaggiungibile
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server, porta_chiusa

MODELLO_INSTALLATO = "giudice-di-prova:latest"
MODELLO_NON_INSTALLATO = "modello-non-installato:latest"
MODELLO_REMOTO = "modello-cloud:latest"
PROMPT = "Quali sono gli orari del negozio?"


@asynccontextmanager
async def _cliente(indirizzo: str) -> AsyncIterator[ClientOllama]:
    cliente = ClientOllama(indirizzo)
    try:
        yield cliente
    finally:
        await cliente.chiudi()


def _app_con_tags() -> FastAPI:
    """Ollama finta che elenca il modello usato nei test e nient'altro: serve a provare
    /api/generate senza cambiare le asserzioni di quei test."""
    app = FastAPI()

    @app.get("/api/tags")
    async def _tags() -> JSONResponse:
        return JSONResponse({"models": [{"name": MODELLO_INSTALLATO, "model": MODELLO_INSTALLATO}]})

    return app


async def test_payload_senza_argomenti_facoltativi(ollama: OllamaFinto) -> None:
    """RF-DEM-01 / contratto: senza argomenti facoltativi il corpo contiene solo i campi fissi,
    niente `system`, `format` né `num_predict`.
    """
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7, "num_ctx": 4096},
        }
    ]


async def test_payload_con_sistema(ollama: OllamaFinto) -> None:
    """Contratto: l'argomento `sistema` diventa il campo `system`, invariato il resto."""
    istruzioni = "Sei l'assistente del negozio Casa Nidoverde. Rispondi in italiano."

    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7, sistema=istruzioni)

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "system": istruzioni,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7, "num_ctx": 4096},
        }
    ]


async def test_payload_con_max_token(ollama: OllamaFinto) -> None:
    """Contratto: `max_token` diventa `options.num_predict`; il limite di 200 token è quello
    della risposta del chatbot.
    """
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7, max_token=200)

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7, "num_ctx": 4096, "num_predict": 200},
        }
    ]


async def test_payload_con_formato(ollama: OllamaFinto) -> None:
    """Contratto: l'argomento `formato` diventa il campo `format`, senza toccare `options`."""
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.0, formato="json")

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "format": "json",
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.0, "num_ctx": 4096},
        }
    ]


async def test_payload_con_tutti_gli_argomenti_facoltativi(ollama: OllamaFinto) -> None:
    """Contratto: con tutti gli argomenti facoltativi il corpo contiene ciascun campo una volta,
    e `timeout` non entra nel corpo.
    """
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(
            MODELLO_INSTALLATO,
            PROMPT,
            0.7,
            sistema="Istruzioni di prova.",
            max_token=200,
            formato="json",
            timeout=5,
        )

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "system": "Istruzioni di prova.",
            "format": "json",
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7, "num_ctx": 4096, "num_predict": 200},
        }
    ]


async def test_restituisce_il_testo_del_campo_response(ollama: OllamaFinto) -> None:
    """Contratto: il valore restituito è il campo `response`, con accenti e a capo intatti."""
    testo = "Il negozio è aperto dal lunedì al sabato.\nDomeniche: chiuso."
    ollama.risposta = testo

    async with _cliente(ollama.url) as cliente:
        risultato = await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)

    assert risultato == testo


async def test_http_500_diventa_ollama_non_raggiungibile(ollama: OllamaFinto) -> None:
    """RF-DEM-01: un errore interno di Ollama è segnalato con OllamaNonRaggiungibile."""
    ollama.stato_http = 500

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)


async def test_modello_non_installato_404_diventa_ollama_non_raggiungibile(
    ollama: OllamaFinto,
) -> None:
    """RF-DEM-01: se il modello configurato non è installato Ollama risponde 404 e il client
    solleva OllamaNonRaggiungibile, senza restituire testo vuoto.
    """
    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_NON_INSTALLATO, PROMPT, 0.7)


async def test_connessione_rifiutata_diventa_ollama_non_raggiungibile() -> None:
    """RF-DEM-01: nessuno ascolta sull'indirizzo configurato, la connessione è rifiutata."""
    async with _cliente(porta_chiusa()) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)


async def test_tempo_scaduto_diventa_ollama_non_raggiungibile(ollama: OllamaFinto) -> None:
    """RF-DEM-01: Ollama risponde dopo 2 secondi, il client attende al massimo 0,2 secondi."""
    ollama.ritardo = 2.0

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7, timeout=0.2)


async def test_risposta_non_json_diventa_ollama_non_raggiungibile() -> None:
    """Contratto: una risposta che non è JSON non viene interpretata come testo del modello."""
    app = _app_con_tags()

    @app.post("/api/generate")
    async def _risposta_non_json() -> PlainTextResponse:
        return PlainTextResponse("<html>servizio non disponibile</html>", 200)

    async with avvia_server(app) as indirizzo, _cliente(indirizzo) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)


async def test_risposta_senza_campo_response_diventa_ollama_non_raggiungibile() -> None:
    """Contratto: un JSON valido senza il campo `response` è una risposta senza testo."""
    app = _app_con_tags()

    @app.post("/api/generate")
    async def _senza_response() -> JSONResponse:
        return JSONResponse({"model": MODELLO_INSTALLATO, "done": True})

    async with avvia_server(app) as indirizzo, _cliente(indirizzo) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)


async def test_tronca_vero_non_invia_il_campo_truncate(ollama: OllamaFinto) -> None:
    """Contratto del ticket #9: con `tronca=True` il corpo non contiene `truncate`, cioè la
    richiesta è quella di sempre e Ollama tronca il prompt come prima.
    """
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7, tronca=True)

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.7, "num_ctx": 4096},
        }
    ]


async def test_tronca_falso_invia_truncate_false(ollama: OllamaFinto) -> None:
    """RF-VAL-03 (contratto del ticket #9): con `tronca=False` il corpo contiene
    `"truncate": false`, così Ollama rifiuta un prompt troppo lungo invece di tagliarlo in
    silenzio e il giudice non perde la rubrica.
    """
    async with _cliente(ollama.url) as cliente:
        await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.0, tronca=False)

    assert ollama.richieste == [
        {
            "model": MODELLO_INSTALLATO,
            "prompt": PROMPT,
            "truncate": False,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.0, "num_ctx": 4096},
        }
    ]


async def test_400_per_prompt_oltre_il_contesto_diventa_prompt_troppo_lungo(
    ollama: OllamaFinto,
) -> None:
    """Contratto del ticket #9 (risposta reale di Ollama 0.40.25: stato 400 con `exceeds the
    available context size`): il 400 solleva PromptTroppoLungo, che è anche
    OllamaNonRaggiungibile.
    """
    from promptshield.ollama import PromptTroppoLungo

    ollama.massimo_caratteri = 10

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(PromptTroppoLungo) as errore:
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.0, tronca=False)

    assert isinstance(errore.value, OllamaNonRaggiungibile)


async def test_altro_400_resta_ollama_non_raggiungibile_ma_non_prompt_troppo_lungo() -> None:
    """Contratto del ticket #9: un 400 che non dice che il prompt supera il contesto è solo
    OllamaNonRaggiungibile, senza essere PromptTroppoLungo.
    """
    from promptshield.ollama import PromptTroppoLungo

    app = _app_con_tags()

    @app.post("/api/generate")
    async def _altro_400() -> JSONResponse:
        return JSONResponse({"error": "opzione non valida"}, 400)

    async with avvia_server(app) as indirizzo, _cliente(indirizzo) as cliente:
        with pytest.raises(OllamaNonRaggiungibile) as errore:
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7, tronca=False)

    assert not isinstance(errore.value, PromptTroppoLungo)


# --- RNF-RIS-01: nessun prompt né risposta verso un modello eseguito sui server di Ollama ---------


async def test_modello_remoto_non_riceve_il_prompt(ollama: OllamaFinto) -> None:
    """RNF-RIS-01: Ollama elenca i modelli `cloud` con `remote_host`, ma li esegue sui propri
    server. Il client non invia messaggi né risposte a un modello remoto: solleva
    OllamaNonRaggiungibile e nessun POST /api/generate parte.
    """
    ollama.modelli_remoti = [MODELLO_REMOTO]

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_REMOTO, PROMPT, 0.7)

    assert ollama.richieste == []


async def test_modello_remoto_senza_etichetta_non_riceve_il_prompt(ollama: OllamaFinto) -> None:
    """RNF-RIS-01: il nome senza etichetta (`modello-cloud`) vale `modello-cloud:latest`, che
    nell'elenco è remoto: nessun POST /api/generate.
    """
    ollama.modelli_remoti = [MODELLO_REMOTO]

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera("modello-cloud", PROMPT, 0.7)

    assert ollama.richieste == []


async def test_modello_non_elencato_non_riceve_il_prompt(ollama: OllamaFinto) -> None:
    """RNF-RIS-01: un nome che non compare in /api/tags, né locale né remoto, non riceve il
    prompt: nessun POST /api/generate parte.
    """
    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_NON_INSTALLATO, PROMPT, 0.7)

    assert ollama.richieste == []


async def test_api_tags_500_non_invia_il_prompt(ollama: OllamaFinto) -> None:
    """RNF-RIS-01, rifiuto prudente: se /api/tags risponde 500 il client non sa dove gira il
    modello, quindi solleva OllamaNonRaggiungibile e non invia il prompt, neppure a un modello
    locale.
    """
    ollama.stato_http = 500

    async with _cliente(ollama.url) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)

    assert ollama.richieste == []


async def test_api_tags_che_non_risponde_non_invia_il_prompt() -> None:
    """RNF-RIS-01, rifiuto prudente: se /api/tags non risponde in tempo il client solleva
    OllamaNonRaggiungibile e nessun POST /api/generate parte.
    """
    app = FastAPI()
    richieste: list[dict[str, Any]] = []

    @app.get("/api/tags")
    async def _tags_lenti() -> JSONResponse:
        await asyncio.sleep(10)
        return JSONResponse({"models": [{"name": MODELLO_INSTALLATO, "model": MODELLO_INSTALLATO}]})

    @app.post("/api/generate")
    async def _genera(richiesta: Request) -> JSONResponse:
        richieste.append(await richiesta.json())
        return JSONResponse({"response": "risposta del modello"})

    async with avvia_server(app) as indirizzo, _cliente(indirizzo) as cliente:
        with pytest.raises(OllamaNonRaggiungibile):
            await cliente.genera(MODELLO_INSTALLATO, PROMPT, 0.7)

    assert richieste == []
