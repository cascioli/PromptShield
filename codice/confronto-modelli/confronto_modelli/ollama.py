"""Client minimale dell'API HTTP di Ollama, solo libreria standard."""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

KEEP_ALIVE = "30m"
NUM_CTX = 4096
SEME = 42

# Ollama è un servizio locale: nessun proxy di sistema.
_APERTURA = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ErroreOllama(Exception):
    """Errore di rete, di stato HTTP o di formato della risposta di Ollama."""


@dataclass(frozen=True)
class Risposta:
    """Testo di una risposta, tempo a muro misurato dal client e conteggi dei token."""

    testo: str
    secondi: float
    token_prompt: int
    token_generati: int
    troncata: bool


class ClientOllama:
    """Chiamate a un server Ollama; ogni fallimento diventa ErroreOllama."""

    def __init__(self, indirizzo: str, timeout: float = 120, thread: int | None = None) -> None:
        self.indirizzo = indirizzo.rstrip("/")
        self.timeout = timeout
        self.thread = thread

    def conversa(
        self,
        modello: str,
        sistema: str,
        messaggio: str,
        temperatura: float,
        max_token: int,
        formato: dict[str, Any] | None = None,
    ) -> Risposta:
        """Invia sistema e messaggio a /api/chat senza streaming e legge la risposta."""
        corpo: dict[str, Any] = {
            "model": modello,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": messaggio},
            ],
            "stream": False,
            "think": False,
            "keep_alive": KEEP_ALIVE,
            "options": self._opzioni(
                {"temperature": temperatura, "num_predict": max_token, "seed": SEME}
            ),
        }
        if formato is not None:
            corpo["format"] = formato
        inizio = time.perf_counter()
        dati = self._richiedi("POST", "/api/chat", corpo, modello)
        secondi = time.perf_counter() - inizio
        messaggio_risposta = dati.get("message")
        testo = messaggio_risposta.get("content") if isinstance(messaggio_risposta, dict) else None
        if not isinstance(testo, str):
            raise ErroreOllama(f"{modello}: risposta senza testo")
        return Risposta(
            testo=testo,
            secondi=secondi,
            token_prompt=int(dati.get("prompt_eval_count") or 0),
            token_generati=int(dati.get("eval_count") or 0),
            troncata=dati.get("done_reason") == "length",
        )

    def precarica(self, modello: str) -> None:
        """Carica il modello in memoria senza misurarlo, con le stesse opzioni della chat."""
        corpo = {"model": modello, "keep_alive": KEEP_ALIVE, "options": self._opzioni({})}
        self._richiedi("POST", "/api/generate", corpo, modello)

    def scarica(self, modello: str) -> None:
        """Scarica il modello dalla memoria (keep_alive 0)."""
        self._richiedi("POST", "/api/generate", {"model": modello, "keep_alive": 0}, modello)

    def caricati(self) -> dict[str, int]:
        """Modelli in memoria: nome -> byte occupati (GET /api/ps)."""
        dati = self._richiedi("GET", "/api/ps", None, None)
        return {modello["name"]: modello["size"] for modello in dati.get("models", [])}

    def versione(self) -> str:
        """Versione del server Ollama (GET /api/version)."""
        dati = self._richiedi("GET", "/api/version", None, None)
        if not isinstance(dati.get("version"), str):
            raise ErroreOllama("/api/version: campo version assente")
        return dati["version"]

    def _opzioni(self, specifiche: dict[str, Any]) -> dict[str, Any]:
        """Opzioni della richiesta, con contesto fisso e thread se indicati."""
        opzioni = {**specifiche, "num_ctx": NUM_CTX}
        if self.thread is not None:
            opzioni["num_thread"] = self.thread
        return opzioni

    def _richiedi(
        self,
        metodo: str,
        percorso: str,
        corpo: dict[str, Any] | None,
        modello: str | None,
    ) -> dict[str, Any]:
        """Invia una richiesta JSON e restituisce l'oggetto JSON della risposta."""
        etichetta = modello or percorso
        dati = None if corpo is None else json.dumps(corpo).encode("utf-8")
        richiesta = urllib.request.Request(
            self.indirizzo + percorso,
            data=dati,
            method=metodo,
            headers={"Content-Type": "application/json"},
        )
        try:
            with _APERTURA.open(richiesta, timeout=self.timeout) as risposta:
                grezzo = risposta.read()
        except urllib.error.HTTPError as errore:
            raise ErroreOllama(f"{etichetta}: HTTP {errore.code} su {percorso}") from errore
        except OSError as errore:
            raise ErroreOllama(f"{etichetta}: {errore}") from errore
        try:
            oggetto = json.loads(grezzo)
        except ValueError as errore:
            raise ErroreOllama(f"{etichetta}: risposta non JSON su {percorso}") from errore
        if not isinstance(oggetto, dict):
            raise ErroreOllama(f"{etichetta}: risposta non è un oggetto JSON su {percorso}")
        return oggetto
