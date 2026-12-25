"""Server HTTP reale su una porta libera, per sostituire i servizi esterni al confine di rete."""

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from starlette.types import ASGIApp


@asynccontextmanager
async def avvia_server(app: ASGIApp) -> AsyncIterator[str]:
    presa = socket.socket()
    presa.bind(("127.0.0.1", 0))
    porta = presa.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    compito = asyncio.create_task(server.serve(sockets=[presa]))
    try:
        while not server.started:
            if compito.done():
                compito.result()
            await asyncio.sleep(0.005)
        yield f"http://127.0.0.1:{porta}"
    finally:
        # Non attendere le richieste ancora aperte, ad esempio quelle che provano un tempo scaduto
        server.should_exit = server.force_exit = True
        await compito
        presa.close()


def porta_chiusa() -> str:
    """Indirizzo su cui nessuno ascolta: la connessione è rifiutata subito."""
    with socket.socket() as presa:
        presa.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{presa.getsockname()[1]}"
