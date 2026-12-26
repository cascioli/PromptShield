"""Uscita di insieme.py, eseguito per intero con un Ollama finto."""

import io
import itertools
import runpy
import urllib.request
from pathlib import Path
from typing import Any

import pytest


# Le prime 2 chiamate caricano i modelli, le 10 successive sono dei modelli da soli
@pytest.mark.parametrize(
    ("persa", "attesa"),
    [(None, 0), (3, 1), (12, 1), (13, 1)],
    ids=["nessuna", "chatbot-da-solo", "giudice-da-solo", "insieme"],
)
def test_uscita_1_se_una_risposta_non_arriva(
    monkeypatch: pytest.MonkeyPatch, persa: int | None, attesa: int
) -> None:
    chiamate = itertools.count(1)

    def rispondi(*_: Any, **__: Any) -> io.BytesIO:
        if next(chiamate) == persa:
            raise TimeoutError
        return io.BytesIO(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", rispondi)
    monkeypatch.setenv("MODELLO_CHATBOT", "chatbot")
    monkeypatch.setenv("MODELLO_GIUDICE", "giudice")
    monkeypatch.setenv("OLLAMA_URL", "http://ollama.test")

    with pytest.raises(SystemExit) as uscita:
        runpy.run_path(str(Path(__file__).with_name("insieme.py")), run_name="__main__")

    assert uscita.value.code == attesa
