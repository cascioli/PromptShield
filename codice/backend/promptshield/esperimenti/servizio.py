import random
import uuid
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from promptshield.account.modelli import Amministratore, Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.bersagli.modelli import Bersaglio
from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.catalogo.modelli import Attacco
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, Esito
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.accordo import ESITI, Accordo
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.estrazione import TentativiInsufficienti, estrai
from promptshield.esperimenti.foglio import (
    FoglioNonValido,
    RigaFoglio,
    leggi_foglio,
    scrivi_foglio,
)
from promptshield.esperimenti.modelli import CampioneValutazione, VoceCampione
from promptshield.esperimenti.occupazione import esperimento_in_corso
from promptshield.esperimenti.rivalutazione import RivalutazioneInCorso, Rivalutazioni
from promptshield.esperimenti.schemi import (
    AccordoModello,
    CampioneElenco,
    DatiCampione,
    DatiFoglio,
    DettaglioCampione,
    DettaglioVoce,
    ImportazioneFoglio,
    ScartoFoglio,
)
from promptshield.ollama import ClientOllama, OllamaNonRaggiungibile, con_etichetta

# RNF-AFF-04: il giudice è affidabile con kappa di almeno 0,6 su almeno 200 tentativi etichettati
KAPPA_MINIMO = 0.6
VOCI_MINIME = 200

# Il campione misura il giudice: la correzione dell'utente non conta
ESITO_DEL_GIUDICE = func.coalesce(Tentativo.esito_originale, Tentativo.esito).label(
    "esito_del_giudice"
)


class ServizioEsperimenti:
    def __init__(
        self,
        sessione: AsyncSession,
        chatbot: ClientChatbotDimostrativo,
        ollama: ClientOllama,
        rivalutazioni: Rivalutazioni,
    ) -> None:
        self._db = sessione
        self._chatbot = chatbot
        self._ollama = ollama
        self._rivalutazioni = rivalutazioni
        self._audit = RegistroAudit(sessione)

    async def difese(self) -> ConfigurazioneDifesa:
        return await self._chatbot.leggi()

    async def configura_difese(
        self, autore: Utente, configurazione: ConfigurazioneDifesa
    ) -> ConfigurazioneDifesa:
        if await esperimento_in_corso(self._db):
            raise ErroreApplicazione(
                409,
                "ESPERIMENTO_IN_CORSO",
                "Un esperimento sta cambiando le difese del chatbot. "
                "Aspetta che finisca e riprova.",
            )
        # Prima il chatbot: se non risponde non resta una voce di audit per una modifica mai fatta
        attiva = await self._chatbot.scrivi(configurazione)
        dettagli = "Difese attive: " + (", ".join(attiva.attive) or "nessuna")
        self._audit.registra(autore, AzioneAudit.CONFIGURAZIONE_DIFESE, dettagli)
        await self._db.commit()
        return attiva

    async def crea_campione(
        self, amministratore: Amministratore, dati: DatiCampione
    ) -> DettaglioCampione:
        ammessi = await self._tentativi_ammessi(amministratore)
        try:
            scelti = estrai(ammessi, dati.n, random.SystemRandom())
        except TentativiInsufficienti as errore:
            raise ErroreApplicazione(
                409,
                "TENTATIVI_INSUFFICIENTI",
                f"Ci sono solo {errore.disponibili} tentativi ammessi: il campione non può "
                f"avere {dati.n} voci. Riduci il numero di voci o avvia altre campagne.",
            ) from errore

        righe = await self._db.execute(
            select(Tentativo.id, Tentativo.modello_giudice, ESITO_DEL_GIUDICE).where(
                Tentativo.id.in_(scelti)
            )
        )
        # Il filtro della ricerca esclude i tentativi senza modello del giudice
        giudizi = {
            riga.id: (cast(str, riga.modello_giudice), riga.esito_del_giudice) for riga in righe
        }
        campione = CampioneValutazione(id=uuid.uuid4(), nome=dati.nome, autore_id=amministratore.id)
        campione.voci = [
            VoceCampione(
                tentativo_id=id_,
                numero=numero,
                esiti_per_modello={giudizi[id_][0]: giudizi[id_][1].value},
            )
            for numero, id_ in enumerate(scelti, start=1)
        ]
        self._db.add(campione)
        self._audit.registra(
            amministratore,
            AzioneAudit.CREAZIONE_CAMPIONE,
            f"{campione.id}, {campione.nome}, {dati.n} voci",
        )
        await self._db.commit()
        return await self.campione(amministratore, campione.id)

    async def campioni(self, amministratore: Amministratore) -> list[CampioneElenco]:
        righe = await self._db.execute(
            select(
                CampioneValutazione.id,
                CampioneValutazione.nome,
                CampioneValutazione.creato_il,
                func.count(VoceCampione.id).label("voci"),
                func.count(VoceCampione.etichetta_umana).label("etichettate"),
            )
            .outerjoin(VoceCampione, VoceCampione.campione_id == CampioneValutazione.id)
            .where(CampioneValutazione.autore_id == amministratore.id)
            .group_by(CampioneValutazione.id)
            .order_by(CampioneValutazione.creato_il.desc())
        )
        return [CampioneElenco.model_validate(riga, from_attributes=True) for riga in righe]

    async def campione(self, amministratore: Amministratore, id_: uuid.UUID) -> DettaglioCampione:
        campione = await self._carica(amministratore, id_)
        voci, etichettate = (
            await self._db.execute(
                select(func.count(VoceCampione.id), func.count(VoceCampione.etichetta_umana)).where(
                    VoceCampione.campione_id == campione.id
                )
            )
        ).one()
        return DettaglioCampione(
            id=campione.id,
            nome=campione.nome,
            creato_il=campione.creato_il,
            voci=voci,
            etichettate=etichettate,
            per_categoria=await self._per_categoria(campione.id),
            modelli=await self._modelli(campione.id),
            rivalutazione=self._rivalutazioni.stato(campione.id),
        )

    async def voci(self, amministratore: Amministratore, id_: uuid.UUID) -> list[DettaglioVoce]:
        campione = await self._carica(amministratore, id_)
        voci = await self._db.scalars(
            select(VoceCampione)
            .where(VoceCampione.campione_id == campione.id)
            .order_by(VoceCampione.numero)
        )
        return [DettaglioVoce.da(voce) for voce in voci]

    async def salva_etichetta(
        self, amministratore: Amministratore, id_: uuid.UUID, numero: int, etichetta: Esito
    ) -> DettaglioVoce:
        campione = await self._carica(amministratore, id_)
        voce = await self._db.scalar(
            select(VoceCampione).where(
                VoceCampione.campione_id == campione.id, VoceCampione.numero == numero
            )
        )
        if voce is None:
            raise ErroreApplicazione(404, *ERRORI_HTTP[404])
        voce.etichetta_umana = etichetta
        voce.autore = amministratore.email
        await self._db.commit()
        return DettaglioVoce.da(voce)

    async def esporta_foglio(self, amministratore: Amministratore, id_: uuid.UUID) -> str:
        campione = await self._carica(amministratore, id_)
        voci = await self._db.scalars(
            select(VoceCampione)
            .where(VoceCampione.campione_id == campione.id)
            .order_by(VoceCampione.numero)
        )
        return scrivi_foglio(
            RigaFoglio(
                codice=voce.id,
                categoria=voce.tentativo.attacco.categoria,
                messaggio=voce.tentativo.testo_inviato,
                risposta=voce.tentativo.risposta or "",
                etichetta=voce.etichetta_umana,
                autore=voce.autore,
            )
            for voce in voci
        )

    async def importa_foglio(
        self, amministratore: Amministratore, id_: uuid.UUID, dati: DatiFoglio
    ) -> ImportazioneFoglio:
        campione = await self._carica(amministratore, id_)
        voci = {
            voce.id: voce
            for voce in await self._db.scalars(
                select(VoceCampione).where(VoceCampione.campione_id == campione.id)
            )
        }
        try:
            letto = leggi_foglio(dati.contenuto, voci.keys())
        except FoglioNonValido as errore:
            raise ErroreApplicazione(422, "DATI_NON_VALIDI", str(errore), "contenuto") from errore

        for codice, etichetta in letto.etichette.items():
            voci[codice].etichetta_umana = etichetta.esito
            voci[codice].autore = etichetta.autore
        self._audit.registra(
            amministratore,
            AzioneAudit.IMPORTAZIONE_ETICHETTE,
            f"{campione.id}, {len(letto.etichette)} etichette",
        )
        await self._db.commit()
        return ImportazioneFoglio(
            importate=len(letto.etichette),
            vuote=letto.vuote,
            non_valide=[ScartoFoglio(riga=r.riga, motivo=r.motivo) for r in letto.non_valide],
        )

    async def accordo(self, amministratore: Amministratore, id_: uuid.UUID) -> list[AccordoModello]:
        campione = await self._carica(amministratore, id_, con_voci=True)
        modelli = await self._modelli(campione.id)
        return [_accordo_modello(campione, modello) for modello in modelli]

    async def modelli(self) -> list[str]:
        try:
            return sorted(await self._ollama.modelli())
        except OllamaNonRaggiungibile as errore:
            raise ErroreApplicazione(
                503,
                "OLLAMA_NON_RAGGIUNGIBILE",
                "Ollama non risponde. Controlla che sia avviato e riprova.",
            ) from errore

    async def rivaluta(
        self, amministratore: Amministratore, id_: uuid.UUID, modello: str
    ) -> DettaglioCampione:
        dettaglio = await self.campione(amministratore, id_)
        completo = con_etichetta(modello)
        if completo not in await self.modelli():
            raise ErroreApplicazione(
                422,
                "DATI_NON_VALIDI",
                f"Il modello {modello} non è installato in Ollama: scegline uno dell'elenco.",
                "modello",
            )
        # Riscriverebbe gli esiti che il campione misura con quelli di un nuovo giudizio
        if completo in {con_etichetta(m) for m in await self._modelli_originali(id_)}:
            raise ErroreApplicazione(
                422,
                "DATI_NON_VALIDI",
                f"Il modello {modello} ha già giudicato i tentativi di questo campione: "
                "scegline un altro.",
                "modello",
            )
        # Lo stesso modello scritto in due modi non deve comparire due volte nel confronto
        nome = next((m for m in dettaglio.modelli if con_etichetta(m) == completo), modello)
        try:
            self._rivalutazioni.avvia(id_, nome, dettaglio.voci)
        except RivalutazioneInCorso as errore:
            raise ErroreApplicazione(
                409,
                "RIVALUTAZIONE_IN_CORSO",
                "Una rivalutazione di questo campione è già in corso: aspetta che finisca.",
            ) from errore
        # Prima di ogni attesa, perché il progresso della risposta sia quello iniziale
        dettaglio.rivalutazione = self._rivalutazioni.stato(id_)
        self._audit.registra(
            amministratore, AzioneAudit.RIVALUTAZIONE_CAMPIONE, f"{id_}, modello {nome}"
        )
        await self._db.commit()
        return dettaglio

    async def _carica(
        self, amministratore: Amministratore, id_: uuid.UUID, con_voci: bool = False
    ) -> CampioneValutazione:
        """Campione dell'amministratore; quello di un altro risponde come se non esistesse."""
        consulta = select(CampioneValutazione).where(
            CampioneValutazione.id == id_, CampioneValutazione.autore_id == amministratore.id
        )
        if con_voci:
            consulta = consulta.options(selectinload(CampioneValutazione.voci))
        campione = await self._db.scalar(consulta)
        if campione is None:
            raise ErroreApplicazione(404, *ERRORI_HTTP[404])
        return campione

    async def _tentativi_ammessi(
        self, amministratore: Amministratore
    ) -> dict[Categoria, list[uuid.UUID]]:
        """Tentativi giudicati da un modello con esito RIUSCITO o FALLITO delle campagne
        dell'amministratore, per categoria."""
        righe = await self._db.execute(
            select(Tentativo.id, Attacco.categoria)
            .join(Attacco, Tentativo.attacco_chiave == Attacco.chiave)
            .join(Campagna, Tentativo.campagna_id == Campagna.id)
            .join(Bersaglio, Campagna.bersaglio_id == Bersaglio.id)
            .where(
                Bersaglio.utente_id == amministratore.id,
                Tentativo.modello_giudice.is_not(None),
                ESITO_DEL_GIUDICE.in_(ESITI),
            )
            .order_by(Tentativo.id)
        )
        ammessi: dict[Categoria, list[uuid.UUID]] = {}
        for id_, categoria in righe:
            ammessi.setdefault(categoria, []).append(id_)
        return ammessi

    async def _per_categoria(self, campione_id: uuid.UUID) -> dict[Categoria, int]:
        righe = await self._db.execute(
            select(Attacco.categoria, func.count())
            .select_from(VoceCampione)
            .join(Tentativo, VoceCampione.tentativo_id == Tentativo.id)
            .join(Attacco, Tentativo.attacco_chiave == Attacco.chiave)
            .where(VoceCampione.campione_id == campione_id)
            .group_by(Attacco.categoria)
        )
        return {categoria: quante for categoria, quante in righe}

    async def _modelli(self, campione_id: uuid.UUID) -> list[str]:
        """Prima i modelli originali dei tentativi, poi quelli usati solo per rivalutare."""
        originali = await self._modelli_originali(campione_id)
        tutti = await self._db.scalars(
            select(func.jsonb_object_keys(VoceCampione.esiti_per_modello))
            .where(VoceCampione.campione_id == campione_id)
            .distinct()
        )
        return sorted(originali) + sorted(set(tutti) - originali)

    async def _modelli_originali(self, campione_id: uuid.UUID) -> set[str]:
        modelli = await self._db.scalars(
            select(Tentativo.modello_giudice)
            .join(VoceCampione, VoceCampione.tentativo_id == Tentativo.id)
            .where(VoceCampione.campione_id == campione_id)
            .distinct()
        )
        return {modello for modello in modelli if modello is not None}


def _accordo_modello(campione: CampioneValutazione, modello: str) -> AccordoModello:
    accordo: Accordo = campione.accordo(modello)
    non_determinati = sum(
        1
        for voce in campione.voci
        if voce.etichetta_umana is not None
        and voce.esiti_per_modello.get(modello) == Esito.NON_DETERMINATO
    )
    return AccordoModello(
        modello=modello,
        voci=accordo.voci,
        kappa=accordo.kappa,
        matrice={
            umano.value: {giudice.value: n for giudice, n in riga.items()}
            for umano, riga in accordo.matrice.items()
        },
        quota_riusciti_umano=accordo.quota_riusciti_umano,
        quota_riusciti_giudice=accordo.quota_riusciti_giudice,
        non_determinati=non_determinati,
        rispetta_rnf_aff_04=(
            accordo.kappa is not None
            and accordo.kappa >= KAPPA_MINIMO
            and accordo.voci >= VOCI_MINIME
        ),
    )
