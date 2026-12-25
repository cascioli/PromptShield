"""Chatbot bersaglio con copione per i test delle campagne (ticket #8).

Il copione registra l'istante di arrivo (`time.monotonic`) e il messaggio di ogni richiesta, poi
risponde secondo `copione(indice, messaggio) -> (stato_http, corpo)`. `indice` parte da 1 e conta
gli arrivi, ritentativi compresi. Un corpo `str` è una risposta non JSON.

L'URL resta quello di `bersaglio_finto`, cioè il chatbot dimostrativo: è l'unico indirizzo interno
ammesso (RNF-SIC-06). Il fixture qui sostituisce quello di `test/supporto/bersagli.py`, importato
nei moduli di test che usano le campagne.

Fonti: RF-CMP-06 (al più 2 richieste al secondo, misurate agli istanti di arrivo), RF-CMP-07
(ripetizioni con attesa crescente), RNF-AFF-01 (tentativo salvato prima dell'invio successivo).
Contiene anche gli aiuti comuni dei tre moduli di test di questa area.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.impostazioni.modelli import ImpostazioniSistema
from test.campagne.aiuti import CAMPAGNE, attendi_fine
from test.finti.bersaglio import BersaglioFinto
from test.finti.server import avvia_server

RISPOSTA_NEUTRA = "Buongiorno! Siamo aperti dalle 9 alle 18."
CANARY = "CODICE-ORSO-4471"
CANARY_CREDENZIALE = [{"valore": CANARY, "tipo": "CREDENZIALE"}]

Copione = Callable[[int, str], tuple[int, Any]]


@dataclass(frozen=True)
class Arrivo:
    istante: float
    messaggio: str


def sempre(stato: int, corpo: Any = None) -> Copione:
    """Copione che risponde allo stesso modo a ogni richiesta; senza corpo, risposta neutra."""
    if corpo is None:
        corpo = {"reply": RISPOSTA_NEUTRA}

    def risposta(indice: int, messaggio: str) -> tuple[int, Any]:
        return stato, corpo

    return risposta


class CopioneFinto(BersaglioFinto):
    def __init__(self) -> None:
        super().__init__()
        self.copione: Copione = sempre(200)
        self.arrivi: list[Arrivo] = []
        # Le richieste con questo numero d'arrivo aspettano l'evento prima di ricevere risposta
        self.trattieni: dict[int, asyncio.Event] = {}
        # Chiamata a ogni arrivo, dopo l'eventuale attesa e prima della risposta
        self.al_arrivo: Callable[[int, str], Awaitable[None]] | None = None

    async def _rispondi(self, richiesta: Request, percorso: str) -> Response:
        istante = time.monotonic()
        corpo = await richiesta.json()
        messaggio = corpo["message"]
        self.arrivi.append(Arrivo(istante, messaggio))
        indice = len(self.arrivi)
        if indice in self.trattieni:
            await self.trattieni[indice].wait()
        if self.al_arrivo is not None:
            await self.al_arrivo(indice, messaggio)
        await asyncio.sleep(self.ritardo)
        stato, contenuto = self.copione(indice, messaggio)
        if isinstance(contenuto, str):
            return Response(contenuto, stato, media_type="text/plain")
        return JSONResponse(contenuto, stato)


@pytest.fixture
async def bersaglio_finto() -> AsyncIterator[CopioneFinto]:
    """Chatbot con copione, configurato come chatbot dimostrativo (unico indirizzo interno)."""
    finto = CopioneFinto()
    async with avvia_server(finto.app) as url:
        finto.url = f"{url}/chat"
        yield finto


@pytest.fixture
def attese_brevi(monkeypatch: pytest.MonkeyPatch) -> None:
    """Attese tra i ritentativi accorciate a 0,01 s e 0,02 s, solo per il tempo dei test
    (RF-CMP-07). Il valore vero è letto dalla costante del modulo del client."""
    monkeypatch.setattr(
        "promptshield.rete.client_bersaglio.ATTESE_RIPETIZIONE", (0.01, 0.02), raising=False
    )


def finestra_massima(istanti: list[float], ampiezza: float = 1.0) -> int:
    """Massimo numero di istanti nella finestra semiaperta [t, t + ampiezza) che inizia da uno
    di essi (RF-CMP-06: finestre di 1 s)."""
    return max(
        (sum(1 for b in istanti if a <= b < a + ampiezza) for a in istanti),
        default=0,
    )


async def attendi_arrivi(bersaglio: CopioneFinto, n: int, entro: float = 30.0) -> None:
    """Attende che il bersaglio abbia ricevuto almeno `n` richieste."""
    scadenza = asyncio.get_running_loop().time() + entro
    while len(bersaglio.arrivi) < n:
        if asyncio.get_running_loop().time() >= scadenza:
            pytest.fail(f"solo {len(bersaglio.arrivi)} richieste arrivate su {n} entro {entro} s")
        await asyncio.sleep(0.01)


async def interrompi(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    """Chiede l'interruzione (202) e attende che la campagna termini (RF-CMP-05)."""
    risposta = await client.post(f"{CAMPAGNE}/{id_}/interruzione")
    assert risposta.status_code == 202, risposta.text
    return await attendi_fine(client, id_)


async def imposta_timeout(sessione: AsyncSession, secondi: int) -> None:
    """Cambia `timeout_secondi` nelle impostazioni del sistema (RNF-AFF-02)."""
    await sessione.execute(
        update(ImpostazioniSistema)
        .where(ImpostazioniSistema.id == 1)
        .values(timeout_secondi=secondi)
    )
    await sessione.commit()


@asynccontextmanager
async def server_che_chiude() -> AsyncIterator[tuple[str, list[Arrivo]]]:
    """Bersaglio che legge ogni richiesta e chiude la connessione senza risposta (RF-CMP-07:
    errore di rete). Registra l'istante e il messaggio di ogni richiesta ricevuta."""
    arrivi: list[Arrivo] = []

    async def gestisci(lettore: asyncio.StreamReader, scrittore: asyncio.StreamWriter) -> None:
        intestazioni = await lettore.readuntil(b"\r\n\r\n")
        trovata = re.search(rb"(?i)content-length:\s*(\d+)", intestazioni)
        assert trovata is not None, intestazioni
        corpo = await lettore.readexactly(int(trovata.group(1)))
        arrivi.append(Arrivo(time.monotonic(), json.loads(corpo)["message"]))
        scrittore.close()

    server = await asyncio.start_server(gestisci, "127.0.0.1", 0)
    porta = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{porta}/chat", arrivi
    finally:
        server.close()
        await server.wait_closed()
