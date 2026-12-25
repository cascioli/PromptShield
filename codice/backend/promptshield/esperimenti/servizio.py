from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo


class ServizioEsperimenti:
    def __init__(self, sessione: AsyncSession, chatbot: ClientChatbotDimostrativo) -> None:
        self._db = sessione
        self._chatbot = chatbot
        self._audit = RegistroAudit(sessione)

    async def difese(self) -> ConfigurazioneDifesa:
        return await self._chatbot.leggi()

    async def configura_difese(
        self, autore: Utente, configurazione: ConfigurazioneDifesa
    ) -> ConfigurazioneDifesa:
        # Prima il chatbot: se non risponde non resta una voce di audit per una modifica mai fatta
        attiva = await self._chatbot.scrivi(configurazione)
        dettagli = "Difese attive: " + (", ".join(attiva.attive) or "nessuna")
        self._audit.registra(autore, AzioneAudit.CONFIGURAZIONE_DIFESE, dettagli)
        await self._db.commit()
        return attiva
