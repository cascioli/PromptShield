from fastapi import FastAPI
from sqlalchemy import select, update

from promptshield import orologio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna
from promptshield.enumerazioni import StatoCampagna
from promptshield.report.generatore import GeneratoreReport
from promptshield.report.modelli import Report


async def all_avvio(app: FastAPI) -> None:
    """Le campagne rimaste in corso alla chiusura risultano interrotte (RNF-AFF-01) e, come
    ogni campagna conclusa o interrotta che ne è priva, ricevono il report."""
    async with app.state.sessioni() as sessione:
        await sessione.execute(
            update(Campagna)
            .where(Campagna.stato.in_(STATI_ATTIVI))
            .values(stato=StatoCampagna.INTERROTTA, terminata_il=orologio.adesso())
        )
        senza_report = await sessione.scalars(
            select(Campagna)
            .outerjoin(Report)
            .where(
                Campagna.stato.in_((StatoCampagna.CONCLUSA, StatoCampagna.INTERROTTA)),
                Report.campagna_id.is_(None),
            )
        )
        for campagna in senza_report:
            await GeneratoreReport(sessione).genera(campagna)
        await sessione.commit()
