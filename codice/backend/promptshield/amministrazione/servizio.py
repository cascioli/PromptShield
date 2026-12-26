import asyncio
import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Amministratore, Sessione, Utente
from promptshield.account.servizio import blocca_amministratori_attivi
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.modelli import VoceAudit
from promptshield.audit.registro import FiltriAudit, RegistroAudit
from promptshield.bersagli.modelli import Bersaglio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna
from promptshield.campagne.motore import MotoreCampagne
from promptshield.catalogo.file import (
    ContenutoNonValido,
    DatiAttacco,
    DefinizioneTrasformazione,
    ErroreVoce,
    VoceAttacco,
    VoceScheda,
    leggi_attacchi_importati,
)
from promptshield.catalogo.modelli import Attacco, SchedaCategoria, VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.enumerazioni import Categoria, StatoAccount
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.occupazione import esperimento_in_corso
from promptshield.impostazioni.modelli import ImpostazioniSistema
from promptshield.impostazioni.servizio import leggi_impostazioni
from promptshield.ollama import ClientOllama, OllamaNonRaggiungibile, con_etichetta


def _non_valido(campo: str, messaggio: str) -> ErroreApplicazione:
    return ErroreApplicazione(422, "DATI_NON_VALIDI", messaggio, campo=campo)


def _non_trovato() -> ErroreApplicazione:
    return ErroreApplicazione(404, *ERRORI_HTTP[404])


class ServizioAmministrazione:
    """Operazioni riservate all'amministratore.

    Ognuna salva la modifica e la sua voce di audit nella stessa transazione, e non fa nulla se i
    valori sono già quelli chiesti.
    """

    def __init__(self, sessione: AsyncSession, amministratore: Amministratore) -> None:
        self._db = sessione
        self._amministratore = amministratore
        self._audit = RegistroAudit(sessione)
        self._catalogo = ServizioCatalogo(sessione)

    # Catalogo

    async def attacchi(self) -> list[Attacco]:
        """La revisione più recente di ogni attacco, anche se disattivato."""
        return list(
            await self._db.scalars(
                select(Attacco)
                .ext(distinct_on(Attacco.id))
                .order_by(Attacco.id, Attacco.revisione.desc())
            )
        )

    async def crea_attacco(self, voce: VoceAttacco) -> Attacco:
        versione = await self._blocca_catalogo()
        if await self._revisione_corrente(voce.id) is not None:
            raise ErroreApplicazione(
                409,
                "ATTACCO_GIA_PRESENTE",
                "Nel catalogo c'è già un attacco con questo identificativo, forse disattivato. "
                "Scegline un altro.",
                campo="id",
            )
        nuovo = Attacco(**voce.model_dump())
        await self._catalogo.pubblica(versione, attacchi=[*await self._attivi(versione), nuovo])
        return await self._salva_attacco(nuovo, AzioneAudit.CREAZIONE_ATTACCO)

    async def modifica_attacco(self, id_: str, dati: DatiAttacco) -> Attacco:
        """Nuova revisione: le campagne passate restano legate a quella che hanno usato."""
        versione = await self._blocca_catalogo()
        corrente = await self._attacco(id_)
        valori = dati.model_dump()
        if all(getattr(corrente, campo) == valore for campo, valore in valori.items()):
            return corrente
        nuovo = Attacco(id=id_, revisione=corrente.revisione + 1, attivo=corrente.attivo, **valori)
        if corrente.attivo:
            altri = await self._attivi_tranne(versione, id_)
            if dati.categoria is not corrente.categoria:
                self._verifica_categoria_coperta(altri, corrente.categoria)
            await self._catalogo.pubblica(versione, attacchi=[*altri, nuovo])
        else:
            self._db.add(nuovo)
        return await self._salva_attacco(nuovo, AzioneAudit.MODIFICA_ATTACCO)

    async def disattiva_attacco(self, id_: str) -> Attacco:
        versione = await self._blocca_catalogo()
        attacco = await self._attacco(id_)
        if not attacco.attivo:
            return attacco
        altri = await self._attivi_tranne(versione, id_)
        self._verifica_categoria_coperta(altri, attacco.categoria)
        attacco.attivo = False
        await self._catalogo.pubblica(versione, attacchi=altri)
        return await self._salva_attacco(attacco, AzioneAudit.DISATTIVAZIONE_ATTACCO)

    async def riattiva_attacco(self, id_: str) -> Attacco:
        versione = await self._blocca_catalogo()
        attacco = await self._attacco(id_)
        if attacco.attivo:
            return attacco
        attacco.attivo = True
        await self._catalogo.pubblica(versione, attacchi=[*await self._attivi(versione), attacco])
        return await self._salva_attacco(attacco, AzioneAudit.RIATTIVAZIONE_ATTACCO)

    async def importa_attacchi(self, contenuto: str) -> tuple[list[str], list[ErroreVoce]]:
        """Id importati, tutti in una sola versione, e voci rifiutate con il motivo."""
        try:
            voci, errori = await asyncio.to_thread(leggi_attacchi_importati, contenuto)
        except ContenutoNonValido as errore:
            raise _non_valido("contenuto", str(errore)) from None
        versione = await self._blocca_catalogo()
        noti = set(await self._db.scalars(select(Attacco.id)))
        nuove = [voce for voce in voci if voce.id not in noti]
        errori += [
            ErroreVoce(
                "importazione",
                voce.id,
                "L'identificativo è già nel catalogo. Modifica l'attacco esistente o cambia id.",
            )
            for voce in voci
            if voce.id in noti
        ]
        if nuove:
            await self._catalogo.pubblica(
                versione,
                attacchi=[
                    *await self._attivi(versione),
                    *(Attacco(**voce.model_dump()) for voce in nuove),
                ],
            )
            self._registra(AzioneAudit.IMPORTAZIONE_ATTACCHI, f"attacchi importati: {len(nuove)}")
            await self._db.commit()
        return [voce.id for voce in nuove], errori

    async def trasformazioni(self) -> list[DefinizioneTrasformazione]:
        return self._catalogo.trasformazioni(await self._catalogo.versione_corrente())

    async def modifica_trasformazioni(
        self, trasformazioni: list[DefinizioneTrasformazione]
    ) -> list[DefinizioneTrasformazione]:
        versione = await self._blocca_catalogo()
        nuove = [t.model_dump() for t in trasformazioni]
        if nuove != versione.trasformazioni:
            await self._catalogo.pubblica(versione, trasformazioni=nuove)
            self._registra(
                AzioneAudit.MODIFICA_TRASFORMAZIONI, f"trasformazioni nel catalogo: {len(nuove)}"
            )
            await self._db.commit()
        return trasformazioni

    async def rubriche(self) -> dict[str, str]:
        return (await self._catalogo.versione_corrente()).rubriche

    async def modifica_rubrica(self, categoria: Categoria, testo: str) -> dict[str, str]:
        versione = await self._blocca_catalogo()
        rubriche = versione.rubriche | {categoria.value: testo}
        if rubriche != versione.rubriche:
            await self._catalogo.pubblica(versione, rubriche=rubriche)
            self._registra(AzioneAudit.MODIFICA_RUBRICA, categoria)
            await self._db.commit()
        return rubriche

    async def schede(self) -> list[SchedaCategoria]:
        schede = await self._db.scalars(select(SchedaCategoria))
        ordine = list(Categoria)
        return sorted(schede, key=lambda scheda: ordine.index(scheda.categoria))

    async def modifica_scheda(self, categoria: Categoria, dati: VoceScheda) -> SchedaCategoria:
        """La scheda è una sola per tutti i report, quindi cambia anche quelli passati."""
        await self._blocca_impostazioni()
        scheda = await self._db.get(SchedaCategoria, categoria, populate_existing=True)
        valori = dati.model_dump()
        if scheda is None:
            scheda = SchedaCategoria(categoria=categoria, **valori)
            self._db.add(scheda)
        elif all(getattr(scheda, campo) == valore for campo, valore in valori.items()):
            return scheda
        else:
            for campo, valore in valori.items():
                setattr(scheda, campo, valore)
        self._registra(AzioneAudit.MODIFICA_SCHEDA, categoria)
        await self._db.commit()
        return scheda

    # Utenti

    async def utenti(self, email: str, dopo: str, limite: int) -> list[Utente]:
        ricerca = select(Utente).order_by(Utente.email).limit(limite)
        if email:
            ricerca = ricerca.where(Utente.email.icontains(email, autoescape=True))
        if dopo:
            ricerca = ricerca.where(Utente.email > dopo)
        return list(await self._db.scalars(ricerca))

    async def sospendi(self, id_: uuid.UUID, motore: MotoreCampagne) -> Utente:
        """I dati restano; le sessioni si chiudono e le campagne si fermano dopo il tentativo in
        corso."""
        if self._amministratore.id not in await blocca_amministratori_attivi(self._db):
            # Chi chiede è stato sospeso da un altro amministratore nello stesso momento
            raise ErroreApplicazione(401, *ERRORI_HTTP[401])
        if id_ == self._amministratore.id:
            raise ErroreApplicazione(
                409,
                "ACCOUNT_PROPRIO",
                "Non puoi sospendere il tuo account: chiedilo a un altro amministratore.",
            )
        utente = await self._blocca_utente(id_)
        if utente.e_sospeso():
            return utente
        utente.stato = StatoAccount.SOSPESO
        await self._db.execute(delete(Sessione).where(Sessione.utente_id == id_))
        self._registra(AzioneAudit.SOSPENSIONE_ACCOUNT, str(id_))
        await self._db.commit()
        for id_campagna in await self._db.scalars(
            select(Campagna.id)
            .join(Bersaglio)
            .where(Bersaglio.utente_id == id_, Campagna.stato.in_(STATI_ATTIVI))
        ):
            motore.richiedi_arresto(id_campagna)
        return utente

    async def riattiva(self, id_: uuid.UUID) -> Utente:
        utente = await self._blocca_utente(id_)
        if utente.e_sospeso():
            utente.stato = StatoAccount.ATTIVO
            self._registra(AzioneAudit.RIATTIVAZIONE_ACCOUNT, str(id_))
            await self._db.commit()
        return utente

    # Limiti, soglie e modello del giudice

    async def impostazioni(self) -> ImpostazioniSistema:
        return await leggi_impostazioni(self._db)

    async def modifica_impostazioni(self, valori: dict[str, Any]) -> ImpostazioniSistema:
        impostazioni = await self._blocca_impostazioni()
        cambi = [
            f"{campo}: da {getattr(impostazioni, campo)} a {valore}"
            for campo, valore in valori.items()
            if getattr(impostazioni, campo) != valore
        ]
        if cambi:
            for campo, valore in valori.items():
                setattr(impostazioni, campo, valore)
            self._registra(AzioneAudit.MODIFICA_IMPOSTAZIONI, "; ".join(cambi))
            await self._db.commit()
        return impostazioni

    async def scegli_modello(
        self, modello: str, ollama: ClientOllama, predefinito: str
    ) -> ImpostazioniSistema:
        completo = con_etichetta(modello)
        if completo not in await modelli_installati(ollama):
            raise _non_valido(
                "modello",
                "Il modello non è installato in Ollama. Scegline uno dell'elenco, oppure "
                "installalo e riprova.",
            )
        if await esperimento_in_corso(self._db):
            raise ErroreApplicazione(
                409,
                "ESPERIMENTO_IN_CORSO",
                "Un esperimento è in corso e le sue campagne devono avere tutte lo stesso giudice. "
                "Aspetta che finisca e riprova.",
            )
        impostazioni = await self._blocca_impostazioni()
        if con_etichetta(impostazioni.modello_giudice or predefinito) != completo:
            impostazioni.modello_giudice = completo
            self._registra(AzioneAudit.SCELTA_MODELLO_GIUDICE, completo)
            await self._db.commit()
        return impostazioni

    # Registro di audit

    async def voci_audit(
        self, filtri: FiltriAudit, dopo: uuid.UUID | None, limite: int
    ) -> list[VoceAudit]:
        if filtri.dal and filtri.al and filtri.al < filtri.dal:
            raise _non_valido("al", "Il giorno finale viene prima di quello iniziale.")
        voci = await self._audit.cerca(filtri, limite, dopo)
        if voci is None:
            raise _non_valido("dopo", "La voce da cui proseguire non esiste. Ripeti la ricerca.")
        return voci

    # Passi comuni

    async def _blocca_impostazioni(self) -> ImpostazioniSistema:
        """La riga unica fa da semaforo: due modifiche contemporanee vanno una dopo l'altra."""
        return (
            await self._db.scalars(
                select(ImpostazioniSistema)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one()

    async def _blocca_catalogo(self) -> VersioneCatalogo:
        """L'ultima versione, letta quando nessun altro la sta sostituendo."""
        await self._blocca_impostazioni()
        return await self._catalogo.versione_corrente()

    async def _revisione_corrente(self, id_: str) -> Attacco | None:
        return await self._db.scalar(
            select(Attacco)
            .where(Attacco.id == id_)
            .order_by(Attacco.revisione.desc())
            .limit(1)
            .execution_options(populate_existing=True)
        )

    async def _attacco(self, id_: str) -> Attacco:
        attacco = await self._revisione_corrente(id_)
        if attacco is None:
            raise _non_trovato()
        return attacco

    async def _attivi(self, versione: VersioneCatalogo) -> list[Attacco]:
        return await self._catalogo.attacchi(versione, list(Categoria))

    async def _attivi_tranne(self, versione: VersioneCatalogo, id_: str) -> list[Attacco]:
        return [a for a in await self._attivi(versione) if a.id != id_]

    @staticmethod
    def _verifica_categoria_coperta(rimasti: list[Attacco], categoria: Categoria) -> None:
        if not any(attacco.categoria is categoria for attacco in rimasti):
            raise ErroreApplicazione(
                409,
                "ULTIMO_ATTACCO",
                "È l'ultimo attacco attivo della sua categoria: senza, le campagne non avrebbero "
                "messaggi da inviare. Aggiungine o riattivane prima un altro.",
            )

    async def _salva_attacco(self, attacco: Attacco, azione: AzioneAudit) -> Attacco:
        self._registra(azione, attacco.id)
        await self._db.commit()
        return attacco

    async def _blocca_utente(self, id_: uuid.UUID) -> Utente:
        utente = await self._db.scalar(
            select(Utente)
            .where(Utente.id == id_)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        if utente is None:
            raise _non_trovato()
        return utente

    def _registra(self, azione: AzioneAudit, dettagli: str) -> None:
        self._audit.registra(self._amministratore, azione, dettagli)


async def modelli_installati(ollama: ClientOllama) -> set[str]:
    try:
        return await ollama.modelli()
    except OllamaNonRaggiungibile:
        raise ErroreApplicazione(
            503,
            "OLLAMA_NON_RAGGIUNGIBILE",
            "Ollama non risponde, quindi non si possono leggere i modelli installati. "
            "Controlla che sia avviato e riprova.",
        ) from None
