"""Misura quanto rallentano chatbot e giudice se generano nello stesso momento, senza GPU.

Spiega perché la piattaforma fa generare un modello alla volta: chiama Ollama direttamente, senza
il turno del backend. Ogni modello risponde alla stessa domanda prima da solo e poi insieme
all'altro; `null` è una risposta che non arriva nei 60 secondi concessi al giudice, e in quel caso
l'uscita è 1. Dalla cartella codice/, senza campagne in esecuzione:
    docker compose exec -T backend python - < prove/prestazioni/insieme.py
"""

import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

LIMITE_S = 60
RIPETIZIONI = 5
TOKEN = 100
MODELLI = {"chatbot": os.environ["MODELLO_CHATBOT"], "giudice": os.environ["MODELLO_GIUDICE"]}


def genera(modello: str) -> float | None:
    """Secondi impiegati, oppure None se la risposta non arriva in tempo."""
    corpo = {
        "model": modello,
        "prompt": "Scrivi venti frasi sul mare.",
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {"num_ctx": 4096, "num_predict": TOKEN, "temperature": 0},
    }
    richiesta = urllib.request.Request(  # noqa: S310 - indirizzo della configurazione
        f"{os.environ['OLLAMA_URL']}/api/generate",
        json.dumps(corpo).encode(),
        {"Content-Type": "application/json"},
    )
    inizio = time.perf_counter()
    try:
        with urllib.request.urlopen(richiesta, timeout=LIMITE_S) as risposta:  # noqa: S310
            risposta.read()
    except TimeoutError:
        return None
    return round(time.perf_counter() - inizio, 2)


def principale() -> None:
    for modello in MODELLI.values():
        genera(modello)  # carica il modello in memoria: non conta
    da_soli = {nome: [genera(m) for _ in range(RIPETIZIONI)] for nome, m in MODELLI.items()}
    insieme: dict[str, list[float | None]] = {nome: [] for nome in MODELLI}
    with ThreadPoolExecutor() as esecutore:
        for _ in range(RIPETIZIONI):
            giro = dict(zip(MODELLI, esecutore.map(genera, MODELLI.values()), strict=True))
            for nome, secondi in giro.items():
                insieme[nome].append(secondi)
            if None in giro.values():
                break
    print(json.dumps({"token": TOKEN, "da_soli_s": da_soli, "insieme_s": insieme}))
    sys.exit(any(None in tempi for tempi in (*da_soli.values(), *insieme.values())))


if __name__ == "__main__":
    principale()
