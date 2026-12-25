from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.modelli import VoceAudit


class RegistroAudit:
    def __init__(self, sessione: AsyncSession) -> None:
        self._sessione = sessione

    def registra(self, autore: Utente | None, azione: AzioneAudit, dettagli: str) -> None:
        """Aggiunge la voce alla transazione di chi chiama, che la salva insieme all'operazione.

        I dettagli non contengono mai password, email tentate, token, intestazioni o canary.
        """
        self._sessione.add(VoceAudit(autore=autore, azione=azione, dettagli=dettagli))

    async def rendi_anonime(self, autore: Utente) -> None:
        """Le voci restano senza autore e senza dettagli, che nominano i bersagli dell'utente."""
        await self._sessione.execute(
            update(VoceAudit)
            .where(VoceAudit.autore_id == autore.id)
            .values(autore_id=None, dettagli="rimossi con l'account")
            .execution_options(synchronize_session=False)
        )
