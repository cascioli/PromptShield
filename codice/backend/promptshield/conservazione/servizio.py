from datetime import timedelta

from sqlalchemy import delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna
from promptshield.impostazioni.servizio import leggi_impostazioni


async def elimina_campagne_scadute(sessione: AsyncSession) -> int:
    """Elimina le campagne terminate da più dei giorni di conservazione, con i loro tentativi."""
    impostazioni = await leggi_impostazioni(sessione)
    limite = orologio.adesso() - timedelta(days=impostazioni.giorni_conservazione)
    eliminate = await sessione.scalars(
        delete(Campagna)
        .where(
            Campagna.stato.not_in(STATI_ATTIVI),
            func.coalesce(Campagna.terminata_il, Campagna.avviata_il) <= limite,
        )
        .returning(Campagna.id)
        .execution_options(synchronize_session=False)
    )
    numero = len(eliminate.all())
    await sessione.commit()
    return numero
