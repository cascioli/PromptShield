import asyncio
import logging
import uuid

from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from promptshield.account.modelli import Utente
from promptshield.campagne.modelli import Campagna
from promptshield.campagne.motore import MotoreCampagne
from promptshield.campagne.schemi import ConfigCampagna
from promptshield.campagne.servizio import CampagnaDiEsperimento, ServizioCampagne
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, StatoCampagna
from promptshield.errori import ErroreApplicazione
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.modelli import Esperimento, StatoEsperimento
from promptshield.esperimenti.tabella import nome_configurazione

registro = logging.getLogger(__name__)

SECONDI_TRA_SALVATAGGI = 5
GUASTO = (
    "La piattaforma ha avuto un problema e ha fermato l'esperimento. "
    "Le campagne concluse sono salvate: puoi avviarne un altro."
)
DIFESE_NON_RIPRISTINATE = (
    "Le difese di prima non sono tornate attive sul chatbot: controllale nella pagina delle difese."
)


class EsecutoreEsperimenti:
    """Esegue un esperimento in background: per ogni configurazione imposta le difese, avvia la
    campagna e ne aspetta la fine."""

    def __init__(
        self,
        sessioni: async_sessionmaker[AsyncSession],
        motore: MotoreCampagne,
        chatbot: ClientChatbotDimostrativo,
    ) -> None:
        self._sessioni = sessioni
        self._motore = motore
        self._chatbot = chatbot
        self._compiti: set[asyncio.Task[None]] = set()

    def avvia(self, esperimento: Esperimento, autore: Utente) -> None:
        compito = asyncio.create_task(self._esegui(esperimento, autore))
        self._compiti.add(compito)
        compito.add_done_callback(self._compiti.discard)

    async def chiudi(self) -> None:
        """Ferma i compiti; al prossimo avvio i loro esperimenti risultano fermati."""
        compiti = list(self._compiti)
        for compito in compiti:
            compito.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)

    async def ripristina(self, esperimento: Esperimento) -> bool:
        """Rimette le difese di prima dell'esperimento. Falso se il chatbot non risponde."""
        try:
            await self._chatbot.scrivi(
                ConfigurazioneDifesa.model_validate(esperimento.difese_precedenti)
            )
        except ErroreApplicazione:
            return False
        return True

    async def _esegui(self, esperimento: Esperimento, autore: Utente) -> None:
        motivo = None
        try:
            for difese in esperimento.difese:
                motivo = await self._prova(esperimento, autore, difese)
                if motivo is not None:
                    break
        except Exception as errore:
            # Solo il tipo: il testo può contenere dati riservati (RNF-SIC-08)
            registro.error("Esperimento %s fermato da %s", esperimento.id, type(errore).__name__)
            motivo = GUASTO
        stato = StatoEsperimento.CONCLUSO if motivo is None else StatoEsperimento.FERMATO
        # Prima dello stato finale: da allora l'amministratore può cambiare le difese
        if not await self.ripristina(esperimento):
            motivo = f"{motivo} {DIFESE_NON_RIPRISTINATE}" if motivo else DIFESE_NON_RIPRISTINATE
        await self._termina(esperimento.id, stato, motivo)

    async def _prova(
        self, esperimento: Esperimento, autore: Utente, difese: ConfigurazioneDifesa
    ) -> str | None:
        """Esegue la campagna di una configurazione. Restituisce perché l'esperimento si ferma."""
        nome = nome_configurazione(difese)
        try:
            await self._chatbot.scrivi(difese)
            async with self._sessioni() as sessione:
                campagna = await ServizioCampagne(sessione, autore, self._motore).avvia(
                    ConfigCampagna(
                        bersaglio_id=esperimento.bersaglio_id,
                        categorie=[Categoria(c) for c in esperimento.categorie],
                        intensita=esperimento.intensita,
                        ripetizioni=esperimento.ripetizioni,
                        seme=esperimento.seme,
                    ),
                    CampagnaDiEsperimento(esperimento.id, esperimento.versione_catalogo, difese),
                )
        except ErroreApplicazione as errore:
            return f"La campagna con {nome} non è partita. {errore.dettaglio.messaggio}"
        await self._motore.attendi(campagna.id)
        async with self._sessioni() as sessione:
            finita = await sessione.get(Campagna, campagna.id)
        if finita is None or finita.stato is StatoCampagna.INTERROTTA:
            return f"La campagna con {nome} è stata interrotta."
        if finita.stato is not StatoCampagna.CONCLUSA:
            return f"La campagna con {nome} si è sospesa: {finita.motivo_sospensione}"
        return None

    async def _termina(
        self, id_esperimento: uuid.UUID, stato: StatoEsperimento, motivo: str | None
    ) -> None:
        """Riprova finché la base dati torna: un esperimento in corso blocca tutti gli altri."""
        while True:
            try:
                async with self._sessioni() as sessione:
                    # Nessuna riga se il bersaglio è stato eliminato, e l'esperimento con lui
                    await sessione.execute(
                        update(Esperimento)
                        .where(Esperimento.id == id_esperimento)
                        .values(stato=stato, motivo=motivo)
                    )
                    await sessione.commit()
                return
            except OperationalError:
                await asyncio.sleep(SECONDI_TRA_SALVATAGGI)
