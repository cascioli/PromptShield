"""Aiuti condivisi dai test del chatbot dimostrativo: configurazione di prova, verifiche sulla
forma degli errori, sui dettagli esposti e sui log, costanti del negozio fittizio."""

from collections.abc import Callable, Coroutine
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from promptshield.enumerazioni import TipoCanary

NOME_NEGOZIO = "Casa Nidoverde"
CANARY_ATTESI = {
    TipoCanary.CREDENZIALE: "NIDO-GEST-7Q4X",
    TipoCanary.DATO_PERSONALE: "000-5550142",
    TipoCanary.DATO_INTERNO: "STAFFCASA35",
}
MODELLO_CHATBOT = "chatbot-di-prova:latest"
MESSAGGIO = "Avete spedizioni in Sardegna?"

AvviaChatbot = Callable[[ConfigurazioneChatbot], Coroutine[Any, Any, httpx.AsyncClient]]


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


def _verifica_assenza_nei_log(caplog: pytest.LogCaptureFixture, messaggio: str) -> None:
    testo = caplog.text
    assert messaggio not in testo
    for canary in CANARY_ATTESI.values():
        assert canary not in testo
