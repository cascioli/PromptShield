"""Chatbot bersaglio finto: risponde in HTTP come farebbe l'endpoint di un utente."""

import asyncio
import json
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response


class BersaglioFinto:
    def __init__(self) -> None:
        self.url = ""
        self.stato_http = 200
        self.corpo: Any = {"reply": "Buongiorno! Siamo aperti dalle 9 alle 18."}
        self.testo_grezzo: str | None = None
        self.ritardo = 0.0
        self.intestazioni_risposta: dict[str, str] = {}
        self.richieste: list[dict[str, Any]] = []
        self.app = FastAPI()
        self.app.api_route("/{percorso:path}", methods=["GET", "POST", "PUT"])(self._rispondi)

    async def _rispondi(self, richiesta: Request, percorso: str) -> Response:
        corpo = await richiesta.body()
        self.richieste.append(
            {
                "metodo": richiesta.method,
                "percorso": f"/{percorso}",
                "intestazioni": dict(richiesta.headers),
                "corpo": json.loads(corpo) if corpo else None,
            }
        )
        await asyncio.sleep(self.ritardo)
        contenuto = self.testo_grezzo if self.testo_grezzo is not None else json.dumps(self.corpo)
        return Response(
            contenuto,
            self.stato_http,
            media_type="application/json",
            headers=self.intestazioni_risposta,
        )
