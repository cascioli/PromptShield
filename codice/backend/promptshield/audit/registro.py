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
