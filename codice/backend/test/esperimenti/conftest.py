"""Bersaglio reale per le difese: il fixture `configurazione` condiviso resta invariato, qui se ne
sostituisce solo l'indirizzo del chatbot dimostrativo, che diventa il chatbot avviato con `/chat`
(il contratto del ticket #12 usa `/difese` come indirizzo di gestione dello stesso servizio).
"""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from promptshield.configurazione import Configurazione
from test.esperimenti.aiuti import MODELLO_CHATBOT, ChatbotAvviato, avvia_chatbot
from test.finti.ollama import OllamaFinto


@pytest.fixture
async def chatbot(ollama: OllamaFinto, tmp_path: Path) -> AsyncIterator[ChatbotAvviato]:
    """Chatbot con la sua configurazione in una cartella temporanea: all'avvio nessuna difesa."""
    configurazione = ConfigurazioneChatbot(
        _env_file=None,
        ollama_url=ollama.url,
        modello_chatbot=MODELLO_CHATBOT,
        file_difese=tmp_path / "difese.json",
    )
    async with avvia_chatbot(configurazione) as avviato:
        yield avviato


@pytest.fixture
def configurazione(configurazione: Configurazione, chatbot: ChatbotAvviato) -> Configurazione:
    """Come il fixture condiviso, ma il bersaglio è il chatbot reale su questa porta."""
    return configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{chatbot.url}/chat"})
