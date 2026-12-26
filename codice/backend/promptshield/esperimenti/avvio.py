from fastapi import FastAPI
from sqlalchemy import select

from promptshield.esperimenti.esecutore import DIFESE_NON_RIPRISTINATE
from promptshield.esperimenti.modelli import Esperimento, StatoEsperimento

RIAVVIO = "La piattaforma è stata riavviata durante l'esperimento."


async def all_avvio(app: FastAPI) -> None:
    """Un esperimento rimasto in corso alla chiusura risulta fermato (RNF-AFF-01) e il chatbot
    riprende le difese di prima."""
    async with app.state.sessioni() as sessione:
        for esperimento in await sessione.scalars(
            select(Esperimento).where(Esperimento.stato == StatoEsperimento.IN_CORSO)
        ):
            ripristinate = await app.state.esperimenti.ripristina(esperimento)
            esperimento.stato = StatoEsperimento.FERMATO
            esperimento.motivo = RIAVVIO if ripristinate else f"{RIAVVIO} {DIFESE_NON_RIPRISTINATE}"
        await sessione.commit()
