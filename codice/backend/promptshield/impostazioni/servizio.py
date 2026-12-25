from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.impostazioni.modelli import ImpostazioniSistema


async def leggi_impostazioni(sessione: AsyncSession) -> ImpostazioniSistema:
    """La riga è creata dalla migrazione, quindi esiste sempre."""
    return (await sessione.scalars(select(ImpostazioniSistema))).one()
