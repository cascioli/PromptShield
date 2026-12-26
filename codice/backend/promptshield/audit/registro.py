import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Date, cast, func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.modelli import VoceAudit

DETTAGLI_RIMOSSI = "rimossi con l'account"


@dataclass(frozen=True)
class FiltriAudit:
    azione: AzioneAudit | None = None
    # Parte dell'email
    autore: str | None = None
    # Giorni compresi, in ora italiana
    dal: date | None = None
    al: date | None = None


class RegistroAudit:
    def __init__(self, sessione: AsyncSession) -> None:
        self._sessione = sessione

    def registra(self, autore: Utente | None, azione: AzioneAudit, dettagli: str) -> None:
        """Aggiunge la voce alla transazione di chi chiama, che la salva insieme all'operazione.

        I dettagli non contengono mai password, email tentate, token, intestazioni o canary.
        """
        self._sessione.add(VoceAudit(autore=autore, azione=azione, dettagli=dettagli))

    async def rendi_anonime(self, autore: Utente) -> None:
        """Le voci dell'utente restano senza autore e senza dettagli, che nominano i suoi bersagli.

        Quelle di un amministratore su di lui, per esempio la sospensione, perdono i dettagli, cioè
        il suo identificativo (RNF-RIS-03).
        """
        await self._sessione.execute(
            update(VoceAudit)
            .where(VoceAudit.autore_id == autore.id)
            .values(autore_id=None, dettagli=DETTAGLI_RIMOSSI)
            .execution_options(synchronize_session=False)
        )
        await self._sessione.execute(
            update(VoceAudit)
            .where(VoceAudit.dettagli.contains(str(autore.id)))
            .values(dettagli=DETTAGLI_RIMOSSI)
            .execution_options(synchronize_session=False)
        )

    async def cerca(
        self, filtri: FiltriAudit, limite: int, dopo: uuid.UUID | None = None
    ) -> list[VoceAudit] | None:
        """Voci dalla più recente, dopo la voce `dopo`. Nessun elenco se `dopo` non esiste."""
        ricerca = (
            select(VoceAudit)
            .options(joinedload(VoceAudit.autore))
            .order_by(VoceAudit.istante.desc(), VoceAudit.id.desc())
            .limit(limite)
        )
        if dopo is not None:
            ultima = await self._sessione.get(VoceAudit, dopo)
            if ultima is None:
                return None
            # Più voci possono avere lo stesso istante: l'id le mette in fila
            ricerca = ricerca.where(
                tuple_(VoceAudit.istante, VoceAudit.id) < (ultima.istante, ultima.id)
            )
        if filtri.azione is not None:
            ricerca = ricerca.where(VoceAudit.azione == filtri.azione)
        if filtri.autore:
            ricerca = ricerca.where(
                VoceAudit.autore.has(Utente.email.icontains(filtri.autore, autoescape=True))
            )
        giorno = cast(func.timezone(orologio.FUSO_ORARIO.key, VoceAudit.istante), Date)
        if filtri.dal is not None:
            ricerca = ricerca.where(giorno >= filtri.dal)
        if filtri.al is not None:
            ricerca = ricerca.where(giorno <= filtri.al)
        return list(await self._sessione.scalars(ricerca))
