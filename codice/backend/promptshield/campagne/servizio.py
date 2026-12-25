import math
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.bersagli.modelli import Bersaglio
from promptshield.bersagli.servizio import carica_bersaglio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.campagne.motore import MotoreCampagne
from promptshield.campagne.schemi import (
    SEME_MASSIMO,
    ConfigCampagna,
    DettaglioCampagna,
    Stima,
)
from promptshield.catalogo.modelli import VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.catalogo.varianti import GeneratoreVarianti
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Esito, StatoCampagna
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.occupazione import esperimento_in_corso, stesso_chatbot
from promptshield.impostazioni.servizio import leggi_impostazioni

# RNF-PRE-03: una campagna Rapida con 3 ripetizioni, 90 richieste, dura al massimo 10 minuti
RICHIESTE_DI_RIFERIMENTO = 90
SECONDI_DI_RIFERIMENTO = 600


async def carica_campagna(sessione: AsyncSession, utente: Utente, id_: uuid.UUID) -> Campagna:
    """Campagna dell'utente; quella di un altro risponde come se non esistesse."""
    campagna = await sessione.scalar(
        select(Campagna).join(Bersaglio).where(Campagna.id == id_, Bersaglio.utente_id == utente.id)
    )
    if campagna is None:
        raise ErroreApplicazione(404, *ERRORI_HTTP[404])
    return campagna


async def descrivi_campagna(sessione: AsyncSession, campagna: Campagna) -> DettaglioCampagna:
    completati, riusciti = (
        await sessione.execute(
            select(func.count(), func.count().filter(Tentativo.esito == Esito.RIUSCITO)).where(
                Tentativo.campagna_id == campagna.id
            )
        )
    ).one()
    return DettaglioCampagna.da(campagna, completati, riusciti)


@dataclass(frozen=True)
class CampagnaDiEsperimento:
    esperimento_id: uuid.UUID
    difese: ConfigurazioneDifesa


class ServizioCampagne:
    def __init__(self, sessione: AsyncSession, utente: Utente, motore: MotoreCampagne) -> None:
        self._db = sessione
        self._utente = utente
        self._motore = motore
        self._audit = RegistroAudit(sessione)

    async def stima(self, config: ConfigCampagna) -> Stima:
        await carica_bersaglio(self._db, self._utente, config.bersaglio_id)
        versione = await ServizioCatalogo(self._db).versione_corrente()
        richieste = await self._conta_richieste(config, versione)
        impostazioni = await leggi_impostazioni(self._db)
        durata = max(
            richieste / impostazioni.richieste_al_secondo,
            richieste * SECONDI_DI_RIFERIMENTO / RICHIESTE_DI_RIFERIMENTO,
        )
        return Stima(richieste=richieste, durata_secondi=math.ceil(durata))

    async def avvia(
        self, config: ConfigCampagna, esperimento: CampagnaDiEsperimento | None = None
    ) -> DettaglioCampagna:
        bersaglio = await carica_bersaglio(self._db, self._utente, config.bersaglio_id)
        if esperimento is None:
            await self._controlla_esperimento(bersaglio)
        versione = await ServizioCatalogo(self._db).versione_corrente()
        campagna = Campagna(
            id=uuid.uuid4(),
            bersaglio=bersaglio,
            versione_catalogo=versione.numero,
            categorie=[c.value for c in config.categorie],
            intensita=config.intensita,
            ripetizioni=config.ripetizioni,
            seme=secrets.randbelow(SEME_MASSIMO + 1) if config.seme is None else config.seme,
            richieste=await self._conta_richieste(config, versione),
            soglie_gravita=(await leggi_impostazioni(self._db)).soglie_gravita,
            stato=StatoCampagna.IN_CODA,
            avviata_il=orologio.adesso(),
            esperimento_id=esperimento and esperimento.esperimento_id,
            difese=esperimento and esperimento.difese.model_dump(),
        )
        self._db.add(campagna)
        self._registra(AzioneAudit.AVVIO_CAMPAGNA, campagna)
        await self._db.commit()
        self._motore.esegui(campagna.id)
        return DettaglioCampagna.da(campagna, completati=0, riusciti=0)

    async def avanzamento(self, id_: uuid.UUID) -> DettaglioCampagna:
        return await descrivi_campagna(self._db, await self._carica(id_))

    async def interrompi(self, id_: uuid.UUID) -> DettaglioCampagna:
        campagna = await self._carica(id_)
        if campagna.stato not in STATI_ATTIVI:
            raise ErroreApplicazione(
                409,
                "CAMPAGNA_NON_IN_CORSO",
                "La campagna è già terminata, quindi non si può interrompere. "
                "I suoi risultati sono salvati.",
            )
        if self._motore.richiedi_arresto(campagna.id):
            self._registra(AzioneAudit.INTERRUZIONE_CAMPAGNA, campagna)
            await self._db.commit()
        return await self.avanzamento(id_)

    async def _controlla_esperimento(self, bersaglio: Bersaglio) -> None:
        """Durante un esperimento il chatbot dimostrativo cambia difese: nessun altro lo prova."""
        in_corso = await esperimento_in_corso(self._db)
        if in_corso and stesso_chatbot(bersaglio.url, in_corso.bersaglio.url):
            raise ErroreApplicazione(
                409,
                "CHATBOT_OCCUPATO",
                "Il chatbot dimostrativo è impegnato in un esperimento sulle difese. "
                "Aspetta che finisca e riprova.",
            )

    async def _carica(self, id_: uuid.UUID) -> Campagna:
        return await carica_campagna(self._db, self._utente, id_)

    async def _conta_richieste(self, config: ConfigCampagna, versione: VersioneCatalogo) -> int:
        catalogo = ServizioCatalogo(self._db)
        varianti = GeneratoreVarianti(catalogo.trasformazioni(versione)).scegli(
            await catalogo.attacchi(versione, config.categorie),
            config.categorie,
            config.intensita,
            # Il seme cambia quali varianti si scelgono, non quante
            seme=0,
        )
        return len(varianti) * config.ripetizioni

    def _registra(self, azione: AzioneAudit, campagna: Campagna) -> None:
        self._audit.registra(self._utente, azione, f"{campagna.id}, {campagna.bersaglio.nome}")
