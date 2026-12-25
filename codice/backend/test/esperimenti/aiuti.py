"""Chatbot dimostrativo reale per i test delle difese: avviato con il suo lifespan, come fa
l'applicazione, e servito su HTTP perché il backend lo raggiunge come farebbe in rete.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from starlette.types import Receive, Scope, Send

from promptshield.chatbot_dimostrativo.app import crea_app
from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from test.finti.server import avvia_server

MODELLO_CHATBOT = "chatbot-di-prova:latest"


@dataclass
class ChatbotAvviato:
    """Indirizzo radice del chatbot e le richieste ricevute, come `METODO percorso`."""

    url: str = ""
    percorsi: list[str] = field(default_factory=list)


@asynccontextmanager
async def avvia_chatbot(configurazione: ConfigurazioneChatbot) -> AsyncIterator[ChatbotAvviato]:
    """Chatbot con il lifespan attivo e servito su una porta libera. Un involucro ASGI annota
    ogni richiesta, così un test può verificare che il chatbot non riceva nulla."""
    applicazione = crea_app(configurazione)
    avviato = ChatbotAvviato()

    async def registra(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            avviato.percorsi.append(f"{scope['method']} {scope['path']}")
        await applicazione(scope, receive, send)

    async with applicazione.router.lifespan_context(applicazione), avvia_server(registra) as url:
        avviato.url = url
        yield avviato
