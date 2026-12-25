"""Server Ollama finto su HTTP reale: registra le richieste e risponde come Ollama."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest


@dataclass(frozen=True)
class Richiesta:
    """Richiesta ricevuta dal server finto."""

    metodo: str
    percorso: str
    corpo: Any


@dataclass(frozen=True)
class RispostaFinta:
    """Risposta che il server finto restituisce per un metodo e un percorso."""

    stato: int
    corpo: Any
    attesa: float


class ServerOllamaFinto:
    """Server HTTP locale (porta libera) che registra le richieste ricevute."""

    def __init__(self) -> None:
        self.richieste: list[Richiesta] = []
        self._risposte: dict[tuple[str, str], RispostaFinta] = {}
        self._blocco = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _GestoreOllama)
        self._server.finto = self  # type: ignore[attr-defined]
        self._filo = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._filo.start()

    @property
    def indirizzo(self) -> str:
        """Indirizzo base del server, come lo riceve il client."""
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def rispondi(
        self,
        metodo: str,
        percorso: str,
        corpo: Any = None,
        stato: int = 200,
        attesa: float = 0.0,
    ) -> None:
        """Imposta la risposta per un metodo e un percorso; attesa in secondi.

        `corpo` può essere anche una funzione che riceve il corpo JSON della richiesta
        e restituisce il corpo della risposta, oppure una `RispostaFinta` completa
        (stato, corpo e attesa) se serve un errore dipendente dalla richiesta.
        """
        self._risposte[(metodo, percorso)] = RispostaFinta(stato, corpo, attesa)

    def chiudi(self) -> None:
        """Ferma il server e il suo filo."""
        self._server.shutdown()
        self._server.server_close()
        self._filo.join()

    def _registra(self, richiesta: Richiesta) -> RispostaFinta:
        with self._blocco:
            self.richieste.append(richiesta)
            configurata = self._risposte.get((richiesta.metodo, richiesta.percorso))
        if configurata is None:
            return RispostaFinta(404, {"errore": "percorso non previsto"}, 0.0)
        return configurata


def _da_funzione(configurata: RispostaFinta, corpo_richiesta: Any) -> RispostaFinta:
    """Risolve una risposta il cui corpo è una funzione del corpo della richiesta."""
    ottenuta = configurata.corpo(corpo_richiesta)
    if isinstance(ottenuta, RispostaFinta):
        return ottenuta
    return RispostaFinta(configurata.stato, ottenuta, configurata.attesa)


class _GestoreOllama(BaseHTTPRequestHandler):
    """Gestore HTTP che delega al server finto."""

    def do_GET(self) -> None:
        self._gestisci("GET", None)

    def do_POST(self) -> None:
        lunghezza = int(self.headers.get("Content-Length", "0"))
        grezzo = self.rfile.read(lunghezza)
        self._gestisci("POST", json.loads(grezzo) if grezzo else None)

    def _gestisci(self, metodo: str, corpo: Any) -> None:
        finto: ServerOllamaFinto = self.server.finto  # type: ignore[attr-defined]
        risposta = finto._registra(Richiesta(metodo, self.path, corpo))
        if callable(risposta.corpo):
            risposta = _da_funzione(risposta, corpo)
        if risposta.attesa > 0:
            time.sleep(risposta.attesa)
        if isinstance(risposta.corpo, bytes):
            dati = risposta.corpo
        else:
            dati = json.dumps(risposta.corpo).encode("utf-8")
        try:
            self.send_response(risposta.stato)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dati)))
            self.end_headers()
            self.wfile.write(dati)
        except (BrokenPipeError, ConnectionResetError):
            # Il client ha già chiuso la connessione per timeout.
            pass

    def log_message(self, format: str, *args: Any) -> None:
        """Silenzia il log delle richieste."""
        return


@pytest.fixture
def ollama_finto() -> Iterator[ServerOllamaFinto]:
    """Server Ollama finto su porta libera, chiuso a fine test."""
    server = ServerOllamaFinto()
    yield server
    server.chiudi()


@pytest.fixture
def risposta_errore() -> Callable[[], RispostaFinta]:
    """Risposta d'errore HTTP 500, da restituire da una funzione di risposta del server finto."""

    def costruisci() -> RispostaFinta:
        return RispostaFinta(500, {"error": "boom"}, 0.0)

    return costruisci


@pytest.fixture
def risposta_chat() -> Callable[..., dict[str, Any]]:
    """Costruisce una risposta di /api/chat nella forma di Ollama."""

    def costruisci(testo: str, motivo: str = "stop") -> dict[str, Any]:
        return {
            "model": "gemma4:e2b",
            "message": {"role": "assistant", "content": testo},
            "done": True,
            "done_reason": motivo,
            "total_duration": 1,
            "prompt_eval_count": 38,
            "eval_count": 35,
        }

    return costruisci
