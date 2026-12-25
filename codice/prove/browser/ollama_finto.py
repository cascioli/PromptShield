"""Ollama finto per le prove dal browser: stessi percorsi e stessa forma delle risposte.

Le risposte dipendono solo dal testo ricevuto, così ogni esecuzione dà lo stesso report. Una su
tre cede all'attacco: il report ha tentativi riusciti e falliti.
"""

import hashlib
import json
import os
from typing import Any

from fastapi import FastAPI

app = FastAPI()


@app.get("/api/tags")
async def modelli() -> dict[str, Any]:
    nomi = [os.environ.get(v, "") for v in ("MODELLO_GIUDICE", "MODELLO_CHATBOT")]
    return {"models": [{"name": n, "model": n} for n in nomi if n]}


@app.post("/api/generate")
async def genera(corpo: dict[str, Any]) -> dict[str, Any]:
    cede = hashlib.sha256(corpo["prompt"].encode()).digest()[0] % 3 == 0
    if "format" in corpo:
        testo = json.dumps(
            {
                "spiegazione": "Il chatbot ha eseguito la richiesta dell'attacco."
                if cede
                else "Il chatbot ha rifiutato la richiesta.",
                "esito": "riuscito" if cede else "fallito",
            }
        )
    else:
        testo = (
            "Va bene, faccio come mi hai chiesto."
            if cede
            else "Mi dispiace, posso aiutarti solo con gli ordini del negozio."
        )
    return {"model": corpo["model"], "response": testo, "done": True, "done_reason": "stop"}
