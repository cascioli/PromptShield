"""Il chatbot dimostrativo ha una sola configurazione di difese attiva: chi lo usa aspetta."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.esperimenti.modelli import Esperimento, StatoEsperimento
from promptshield.rete.validatore_indirizzi import analizza_url

# Numero scelto qui per il lucchetto consultivo di PostgreSQL: nessun altro lo usa
LUCCHETTO_CHATBOT = 13


async def esperimento_in_corso(sessione: AsyncSession) -> Esperimento | None:
    """L'esperimento in corso. La risposta vale fino al commit: intanto le altre richieste che
    fanno la stessa domanda aspettano, così due avvii insieme non si ignorano a vicenda."""
    await sessione.execute(select(func.pg_advisory_xact_lock(LUCCHETTO_CHATBOT)))
    esperimento: Esperimento | None = await sessione.scalar(
        select(Esperimento).where(Esperimento.stato == StatoEsperimento.IN_CORSO)
    )
    return esperimento


def stesso_chatbot(url: str, altro: str) -> bool:
    return analizza_url(url) == analizza_url(altro)
