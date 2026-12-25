"""Fixture del chatbot dimostrativo: un'applicazione avviata per ogni chiamata, con lifespan."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack

import httpx
import pytest

from promptshield.chatbot_dimostrativo.app import crea_app
from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from test.chatbot_dimostrativo.aiuti import AvviaChatbot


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
