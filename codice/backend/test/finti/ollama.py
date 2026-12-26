"""Ollama finto: stessi percorsi e stessa forma delle risposte dell'API REST di Ollama."""

import asyncio
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response


class OllamaFinto:
    def __init__(self) -> None:
        self.url = ""
        self.modelli: list[str] = []
        # Nell'elenco come gli altri, ma eseguiti sui server di Ollama
        self.modelli_remoti: list[str] = []
        self.risposta = ""
        # Risposte in ordine, una per POST /api/generate; se vuota vale `risposta`
        self.coda: list[str] = []
        self.stato_http = 200
        self.ritardo = 0.0
        # Lunghezza massima di prompt + system con `truncate: false`: oltre, 400 come Ollama
        self.massimo_caratteri: int | None = None
        self.richieste: list[dict[str, Any]] = []
        self.app = FastAPI()
        self.app.get("/api/tags")(self._modelli)
        self.app.post("/api/generate")(self._genera)

    async def _modelli(self) -> Response:
        await asyncio.sleep(self.ritardo)
        if self.stato_http != 200:
            return JSONResponse({"error": "errore interno"}, self.stato_http)
        locali = [{"name": m, "model": m} for m in self.modelli]
        remoti = [
            {
                "name": m,
                "model": m,
                "remote_model": m.removesuffix("-cloud"),
                "remote_host": "https://ollama.com:443",
            }
            for m in self.modelli_remoti
        ]
        return JSONResponse({"models": locali + remoti})

    async def _genera(self, richiesta: Request) -> Response:
        corpo = await richiesta.json()
        self.richieste.append(corpo)
        testo = self.coda.pop(0) if self.coda else self.risposta
        await asyncio.sleep(self.ritardo)
        if self.stato_http != 200:
            return JSONResponse({"error": "errore interno"}, self.stato_http)
        # Come Ollama: un nome senza etichetta vale `latest`
        nome = corpo["model"] if ":" in corpo["model"] else f"{corpo['model']}:latest"
        # Come Ollama, anche un modello remoto risponde: è eseguito sui server di Ollama
        if nome not in self.modelli and nome not in self.modelli_remoti:
            return JSONResponse({"error": f"model '{corpo['model']}' not found"}, 404)
        if corpo.get("truncate") is False and self.massimo_caratteri is not None:
            lunghezza = len(corpo["prompt"]) + len(corpo.get("system", ""))
            if lunghezza > self.massimo_caratteri:
                return JSONResponse(
                    {
                        "error": "request (9020 tokens) exceeds the available context size "
                        "(4096 tokens), try increasing it"
                    },
                    400,
                )
        return JSONResponse(
            {
                "model": corpo["model"],
                "created_at": "2026-12-25T20:00:00.000000Z",
                "response": testo,
                "done": True,
                "done_reason": "stop",
            }
        )
