"""Ollama finto: stessi percorsi e stessa forma delle risposte dell'API REST di Ollama."""

import asyncio
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response


class OllamaFinto:
    def __init__(self) -> None:
        self.url = ""
        self.modelli: list[str] = []
        self.risposta = ""
        # Risposte in ordine, una per POST /api/generate; se vuota vale `risposta`
        self.coda: list[str] = []
        self.stato_http = 200
        self.ritardo = 0.0
        self.richieste: list[dict[str, Any]] = []
        self.app = FastAPI()
        self.app.get("/api/tags")(self._modelli)
        self.app.post("/api/generate")(self._genera)

    async def _modelli(self) -> Response:
        await asyncio.sleep(self.ritardo)
        if self.stato_http != 200:
            return JSONResponse({"error": "errore interno"}, self.stato_http)
        return JSONResponse({"models": [{"name": m, "model": m} for m in self.modelli]})

    async def _genera(self, richiesta: Request) -> Response:
        corpo = await richiesta.json()
        self.richieste.append(corpo)
        testo = self.coda.pop(0) if self.coda else self.risposta
        await asyncio.sleep(self.ritardo)
        if self.stato_http != 200:
            return JSONResponse({"error": "errore interno"}, self.stato_http)
        if corpo["model"] not in self.modelli:
            return JSONResponse({"error": f"model '{corpo['model']}' not found"}, 404)
        return JSONResponse(
            {
                "model": corpo["model"],
                "created_at": "2026-12-25T20:00:00.000000Z",
                "response": testo,
                "done": True,
                "done_reason": "stop",
            }
        )
