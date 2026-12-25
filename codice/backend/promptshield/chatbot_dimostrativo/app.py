"""Applicazione del chatbot dimostrativo, separata dal backend, solo in rete interna."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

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
        return RispostaChat(reply=await _chatbot(richiesta).rispondi(corpo.message))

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
