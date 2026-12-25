import asyncio
import logging

from fastapi import FastAPI

from promptshield.conservazione.servizio import elimina_campagne_scadute

registro = logging.getLogger(__name__)

INTERVALLO: float = 3600


async def all_avvio(app: FastAPI) -> None:
    """Elimina le campagne scadute subito e poi a ogni intervallo (RNF-RIS-02)."""
    await _giro(app)
    app.state.compiti.append(asyncio.create_task(_ripeti(app)))


async def _ripeti(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(INTERVALLO)
        await _giro(app)


async def _giro(app: FastAPI) -> None:
    try:
        async with app.state.sessioni() as sessione:
            numero = await elimina_campagne_scadute(sessione)
    except Exception as errore:
        # Un guasto passeggero non deve fermare i giri successivi
        registro.error("Campagne scadute non eliminate: %s", type(errore).__name__)
        return
    if numero:
        registro.info("Campagne scadute eliminate: %d", numero)
