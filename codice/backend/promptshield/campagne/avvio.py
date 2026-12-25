from fastapi import FastAPI
from sqlalchemy import update

from promptshield import orologio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna
from promptshield.enumerazioni import StatoCampagna


async def all_avvio(app: FastAPI) -> None:
    """Le campagne rimaste in corso alla chiusura risultano interrotte (RNF-AFF-01)."""
    async with app.state.sessioni() as sessione:
        await sessione.execute(
            update(Campagna)
            .where(Campagna.stato.in_(STATI_ATTIVI))
            .values(stato=StatoCampagna.INTERROTTA, terminata_il=orologio.adesso())
        )
        await sessione.commit()
