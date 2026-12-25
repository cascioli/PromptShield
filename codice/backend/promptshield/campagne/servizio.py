import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.modelli import VoceAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.bersagli.modelli import Bersaglio
from promptshield.bersagli.servizio import carica_bersaglio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.campagne.motore import MotoreCampagne
from promptshield.campagne.schemi import (
    SEME_MASSIMO,
    BersaglioCampagna,
    ConfigCampagna,
    DettaglioCampagna,
    Stima,
    Storico,
    VoceStorico,
)
from promptshield.catalogo.modelli import VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.catalogo.varianti import GeneratoreVarianti
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, Esito, StatoCampagna
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.occupazione import esperimento_in_corso, stesso_chatbot
from promptshield.impostazioni.servizio import leggi_impostazioni
from promptshield.report.modelli import Report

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
    versione_catalogo: int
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
        await self.verifica_limite()
        versione = (
            await ServizioCatalogo(self._db).versione_corrente()
            if esperimento is None
            else await self._db.get_one(VersioneCatalogo, esperimento.versione_catalogo)
        )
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

    async def riesegui(self, id_: uuid.UUID) -> DettaglioCampagna:
        """Stessa configurazione e stesso seme sul bersaglio com'è ora, per verificare le
        correzioni."""
        campagna = await self._carica(id_)
        return await self.avvia(
            ConfigCampagna(
                bersaglio_id=campagna.bersaglio_id,
                categorie=[Categoria(c) for c in campagna.categorie],
                intensita=campagna.intensita,
                ripetizioni=campagna.ripetizioni,
                seme=campagna.seme,
            )
        )

    async def storico(self, id_bersaglio: uuid.UUID) -> Storico:
        bersaglio = await carica_bersaglio(self._db, self._utente, id_bersaglio)
        righe = await self._db.execute(
            select(Campagna, Report.punteggio)
            .outerjoin(Report)
            .where(Campagna.bersaglio_id == bersaglio.id)
            .order_by(Campagna.avviata_il.desc(), Campagna.id)
        )
        return Storico(
            bersaglio=BersaglioCampagna(id=bersaglio.id, nome=bersaglio.nome),
            campagne=[VoceStorico.da(campagna, punteggio) for campagna, punteggio in righe],
        )

    async def verifica_limite(self, quante: int = 1) -> None:
        """Rifiuta se oggi l'utente non può avviare altre `quante` campagne.

        Conta gli avvii nel registro di audit, che restano anche se si elimina il bersaglio con
        le sue campagne. Il blocco sull'utente vale fino alla fine della transazione, così due
        avvii contemporanei non occupano lo stesso posto.
        """
        await self._db.execute(
            select(Utente.id).where(Utente.id == self._utente.id).with_for_update(key_share=True)
        )
        massimo = (await leggi_impostazioni(self._db)).max_campagne_giornaliere
        oggi = orologio.adesso().astimezone(orologio.FUSO_ORARIO).date()
        avviate = await self._db.scalar(
            select(func.count()).where(
                VoceAudit.autore_id == self._utente.id,
                VoceAudit.azione == AzioneAudit.AVVIO_CAMPAGNA,
                VoceAudit.istante >= datetime.combine(oggi, time.min, orologio.FUSO_ORARIO),
            )
        )
        if (avviate or 0) + quante > massimo:
            limite = (
                f"Il limite è di {massimo} {'campagna' if massimo == 1 else 'campagne'} al giorno "
                f"e oggi ne hai già {'avviata' if avviate == 1 else 'avviate'} {avviate}."
            )
            domani = f"dalle 00:00 del {oggi + timedelta(days=1):%d/%m/%Y} (ora italiana)."
            if quante == 1:
                messaggio = f"{limite} Potrai avviarne un'altra {domani}"
            else:
                # Domani basta solo se l'esperimento, di almeno due campagne, sta tutto in un giorno
                if quante <= massimo:
                    alternativa = f" oppure riprovare {domani}"
                elif massimo > 1:
                    alternativa = f" oppure scegliere al massimo {massimo} configurazioni."
                else:
                    alternativa = "."
                messaggio = (
                    f"L'esperimento richiede {quante} campagne. {limite} "
                    f"Puoi alzare il limite nelle impostazioni{alternativa}"
                )
            raise ErroreApplicazione(409, "LIMITE_GIORNALIERO", messaggio)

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
