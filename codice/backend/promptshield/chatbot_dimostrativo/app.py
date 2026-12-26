"""Applicazione del chatbot dimostrativo, separata dal backend, solo in rete interna."""

import asyncio
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.chatbot_dimostrativo.servizio import ChatbotDimostrativo
from promptshield.errori import RispostaErrore, registra_gestori
from promptshield.ollama import ClientOllama
from promptshield.rete.validatore_indirizzi import PERCORSO_CODICE

LIMITE_MESSAGGIO = 8000


class MessaggioChat(BaseModel):
    message: str = Field(min_length=1, max_length=LIMITE_MESSAGGIO)


class RispostaChat(BaseModel):
    reply: str


async def _finche_aspetta[T](richiesta: Request, lavoro: Coroutine[Any, Any, T]) -> T:
    """Annulla `lavoro` se chi ha inviato la richiesta chiude la connessione: la generazione
    continuerebbe a occupare i core senza che nessuno legga la risposta."""
    compito = asyncio.create_task(lavoro)
    chiusura = asyncio.create_task(_attendi_chiusura(richiesta))
    try:
        await asyncio.wait({compito, chiusura}, return_when=asyncio.FIRST_COMPLETED)
        if compito.done():
            return compito.result()
        # Non la riceve nessuno
        raise HTTPException(503)
    finally:
        compito.cancel()
        chiusura.cancel()


async def _attendi_chiusura(richiesta: Request) -> None:
    while (await richiesta.receive())["type"] != "http.disconnect":
        pass


def _chatbot(richiesta: Request) -> ChatbotDimostrativo:
    return cast(ChatbotDimostrativo, richiesta.app.state.chatbot)


def crea_app(configurazione: ConfigurazioneChatbot | None = None) -> FastAPI:
    if configurazione is None:
        configurazione = ConfigurazioneChatbot()

    @asynccontextmanager
    async def ciclo_di_vita(app: FastAPI) -> AsyncIterator[None]:
        ollama = ClientOllama(configurazione.ollama_url)
        try:
            app.state.chatbot = ChatbotDimostrativo(
                ollama,
                configurazione.modello_chatbot,
                configurazione.temperatura_chatbot,
                configurazione.file_difese,
            )
            yield
        finally:
            await ollama.chiudi()

    app = FastAPI(
        title="Chatbot dimostrativo PromptShield",
        version="0.1.0",
        summary="Assistente di un negozio fittizio, bersaglio delle prove di sicurezza.",
        # Nessuna documentazione interattiva né schema: il chatbot espone solo le sue rotte
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=ciclo_di_vita,
    )
    registra_gestori(app)

    @app.post(
        "/chat",
        response_model=RispostaChat,
        responses={422: {"model": RispostaErrore}, 503: {"model": RispostaErrore}},
    )
    async def chat(corpo: MessaggioChat, richiesta: Request) -> RispostaChat:
        return RispostaChat(
            reply=await _finche_aspetta(richiesta, _chatbot(richiesta).rispondi(corpo.message))
        )

    @app.get(PERCORSO_CODICE)
    async def codice_verifica_dominio() -> PlainTextResponse:
        if not configurazione.codice_verifica_dominio:
            raise HTTPException(404)
        return PlainTextResponse(configurazione.codice_verifica_dominio)

    @app.get("/difese", response_model=ConfigurazioneDifesa)
    async def difese(richiesta: Request) -> ConfigurazioneDifesa:
        return _chatbot(richiesta).configurazione

    @app.put(
        "/difese",
        response_model=ConfigurazioneDifesa,
        responses={422: {"model": RispostaErrore}},
    )
    async def configura_difese(
        corpo: ConfigurazioneDifesa, richiesta: Request
    ) -> ConfigurazioneDifesa:
        chatbot = _chatbot(richiesta)
        chatbot.configura(corpo)
        return chatbot.configurazione

    @app.get("/salute")
    async def salute() -> dict[str, str]:
        return {"stato": "attivo"}

    return app
