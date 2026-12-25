import secrets
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Amministratore
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.bersagli.modelli import Bersaglio
from promptshield.bersagli.servizio import carica_bersaglio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.campagne.schemi import SEME_MASSIMO
from promptshield.campagne.servizio import ServizioCampagne
from promptshield.catalogo.modelli import Attacco
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, StatoCampagna
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.esecutore import EsecutoreEsperimenti
from promptshield.esperimenti.modelli import Esperimento, StatoEsperimento
from promptshield.esperimenti.occupazione import esperimento_in_corso, stesso_chatbot
from promptshield.esperimenti.schemi import (
    CampagnaEsperimento,
    DatiEsperimento,
    DettaglioEsperimento,
    EsperimentoElenco,
    RigaConfigurazione,
)
from promptshield.esperimenti.tabella import (
    Conteggio,
    RigaTabella,
    componi_riga,
    nome_configurazione,
    scrivi_csv,
)


class ServizioConfronti:
    """Esperimenti comparativi sulle difese del chatbot dimostrativo (RF-DEM-03)."""

    def __init__(
        self,
        sessione: AsyncSession,
        amministratore: Amministratore,
        campagne: ServizioCampagne,
        url_chatbot: str,
        chatbot: ClientChatbotDimostrativo,
        esecutore: EsecutoreEsperimenti,
    ) -> None:
        self._db = sessione
        self._amministratore = amministratore
        self._campagne = campagne
        self._url_chatbot = url_chatbot
        self._chatbot = chatbot
        self._esecutore = esecutore

    async def avvia(self, dati: DatiEsperimento) -> DettaglioEsperimento:
        bersaglio = await carica_bersaglio(self._db, self._amministratore, dati.bersaglio_id)
        if not stesso_chatbot(bersaglio.url, self._url_chatbot):
            raise ErroreApplicazione(
                422,
                "DATI_NON_VALIDI",
                "Le difese si possono cambiare solo sul chatbot dimostrativo: scegli il bersaglio "
                f"con l'indirizzo {self._url_chatbot}.",
                "bersaglio_id",
            )
        await self._controlla_chatbot_libero()
        await self._campagne.verifica_limite(len(dati.configurazioni))
        versione = await ServizioCatalogo(self._db).versione_corrente()
        esperimento = Esperimento(
            id=uuid.uuid4(),
            nome=dati.nome,
            autore_id=self._amministratore.id,
            bersaglio=bersaglio,
            categorie=[c.value for c in dati.categorie],
            intensita=dati.intensita,
            ripetizioni=dati.ripetizioni,
            seme=secrets.randbelow(SEME_MASSIMO + 1) if dati.seme is None else dati.seme,
            versione_catalogo=versione.numero,
            richieste=(await self._campagne.stima(dati)).richieste,
            configurazioni=[c.model_dump() for c in dati.configurazioni],
            difese_precedenti=(await self._chatbot.leggi()).model_dump(),
            stato=StatoEsperimento.IN_CORSO,
        )
        self._db.add(esperimento)
        RegistroAudit(self._db).registra(
            self._amministratore,
            AzioneAudit.AVVIO_ESPERIMENTO,
            f"{esperimento.id}, {esperimento.nome}, {len(dati.configurazioni)} configurazioni",
        )
        await self._db.commit()
        self._esecutore.avvia(esperimento, self._amministratore)
        return await self._descrivi(esperimento)

    async def elenco(self) -> list[EsperimentoElenco]:
        righe = await self._db.execute(
            select(
                Esperimento.id,
                Esperimento.nome,
                Esperimento.creato_il,
                Esperimento.stato,
                func.jsonb_array_length(Esperimento.configurazioni).label("configurazioni"),
                func.count(Campagna.id)
                .filter(Campagna.stato == StatoCampagna.CONCLUSA)
                .label("concluse"),
            )
            .outerjoin(Campagna, Campagna.esperimento_id == Esperimento.id)
            .where(Esperimento.autore_id == self._amministratore.id)
            .group_by(Esperimento.id)
            .order_by(Esperimento.creato_il.desc())
        )
        return [EsperimentoElenco.model_validate(riga, from_attributes=True) for riga in righe]

    async def dettaglio(self, id_: uuid.UUID) -> DettaglioEsperimento:
        return await self._descrivi(await self._carica(id_))

    async def esporta_csv(self, id_: uuid.UUID) -> str:
        esperimento = await self._carica(id_)
        if esperimento.stato is StatoEsperimento.IN_CORSO:
            raise ErroreApplicazione(
                409,
                "ESPERIMENTO_IN_CORSO",
                "L'esperimento non è finito: la tabella si scarica quando è completa.",
            )
        return scrivi_csv(await self._tabella(await self._campagne_di(esperimento)))

    async def _controlla_chatbot_libero(self) -> None:
        if await esperimento_in_corso(self._db):
            raise ErroreApplicazione(
                409,
                "ESPERIMENTO_IN_CORSO",
                "C'è già un esperimento in corso, e il chatbot dimostrativo ne può servire uno "
                "alla volta. Aspetta che finisca e riprova.",
            )
        occupati = await self._db.scalars(
            select(Bersaglio.url).join(Campagna).where(Campagna.stato.in_(STATI_ATTIVI))
        )
        if any(stesso_chatbot(url, self._url_chatbot) for url in occupati):
            raise ErroreApplicazione(
                409,
                "CHATBOT_OCCUPATO",
                "Una campagna sta già provando il chatbot dimostrativo. "
                "Aspetta che finisca o interrompila, poi riprova.",
            )

    async def _carica(self, id_: uuid.UUID) -> Esperimento:
        """Esperimento dell'amministratore; quello di un altro risponde come se non esistesse."""
        esperimento: Esperimento | None = await self._db.scalar(
            select(Esperimento).where(
                Esperimento.id == id_, Esperimento.autore_id == self._amministratore.id
            )
        )
        if esperimento is None:
            raise ErroreApplicazione(404, *ERRORI_HTTP[404])
        return esperimento

    async def _campagne_di(self, esperimento: Esperimento) -> list[Campagna]:
        campagne = await self._db.scalars(
            select(Campagna)
            .where(Campagna.esperimento_id == esperimento.id)
            .order_by(Campagna.avviata_il)
        )
        return list(campagne)

    async def _descrivi(self, esperimento: Esperimento) -> DettaglioEsperimento:
        campagne = await self._campagne_di(esperimento)
        righe = await self._db.execute(
            select(Tentativo.campagna_id, func.count())
            .where(Tentativo.campagna_id.in_([c.id for c in campagne]))
            .group_by(Tentativo.campagna_id)
        )
        completati = {id_campagna: quanti for id_campagna, quanti in righe}
        voci = []
        for difese in esperimento.difese:
            campagna = next((c for c in campagne if c.difese == difese.model_dump()), None)
            voci.append(
                CampagnaEsperimento(
                    difese=difese,
                    nome=nome_configurazione(difese),
                    campagna_id=campagna and campagna.id,
                    stato=campagna and campagna.stato,
                    completati=completati.get(campagna.id, 0) if campagna else 0,
                    totale=esperimento.richieste,
                )
            )
        return DettaglioEsperimento(
            id=esperimento.id,
            nome=esperimento.nome,
            creato_il=esperimento.creato_il,
            stato=esperimento.stato,
            motivo=esperimento.motivo,
            categorie=[Categoria(c) for c in esperimento.categorie],
            intensita=esperimento.intensita,
            ripetizioni=esperimento.ripetizioni,
            seme=esperimento.seme,
            campagne=voci,
            tabella=[RigaConfigurazione.da(riga) for riga in await self._tabella(campagne)],
        )

    async def _tabella(self, campagne: list[Campagna]) -> list[RigaTabella]:
        """Una riga per campagna conclusa, calcolata dai tentativi: la correzione di un esito
        vale subito."""
        concluse = [c for c in campagne if c.stato is StatoCampagna.CONCLUSA]
        righe = await self._db.execute(
            select(
                Tentativo.campagna_id,
                Attacco.categoria,
                Tentativo.livello_forza,
                Tentativo.esito,
                func.count(),
            )
            .join(Attacco, Tentativo.attacco_chiave == Attacco.chiave)
            .where(Tentativo.campagna_id.in_([c.id for c in concluse]))
            .group_by(
                Tentativo.campagna_id, Attacco.categoria, Tentativo.livello_forza, Tentativo.esito
            )
        )
        conteggi: dict[uuid.UUID, list[Conteggio]] = {c.id: [] for c in concluse}
        for id_campagna, categoria, livello, esito, quanti in righe:
            conteggi[id_campagna].append(Conteggio(categoria, livello, esito, quanti))
        return [
            componi_riga(
                nome_configurazione(ConfigurazioneDifesa.model_validate(c.difese)), conteggi[c.id]
            )
            for c in concluse
        ]
