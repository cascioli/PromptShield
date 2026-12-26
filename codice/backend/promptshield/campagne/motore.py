import asyncio
import logging
import uuid
from collections import deque
from dataclasses import dataclass, field

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.bersagli.mascheramento import maschera
from promptshield.bersagli.modelli import Bersaglio
from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.catalogo.modelli import VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.catalogo.varianti import GeneratoreVarianti, Richiesta
from promptshield.cifratura import ServizioCifratura
from promptshield.enumerazioni import Categoria, Esito, StatoCampagna, TipoCanary
from promptshield.impostazioni.servizio import leggi_impostazioni
from promptshield.ollama import ClientOllama
from promptshield.report.generatore import GeneratoreReport
from promptshield.rete.client_bersaglio import CausaErrore, ClientBersaglio, RispostaBersaglio
from promptshield.rete.limitatore import LimitatoreFrequenza
from promptshield.rete.validatore_indirizzi import ValidatoreIndirizzi
from promptshield.valutazione.esito import EsitoValutazione
from promptshield.valutazione.giudice import GiudiceLLM
from promptshield.valutazione.regole import ContestoValutazione
from promptshield.valutazione.valutatore import Valutatore

registro = logging.getLogger(__name__)

MAX_RIPETIZIONI = 2
MAX_ERRORI = 10
TENTATIVI_OSSERVATI = 20
SECONDI_TRA_SALVATAGGI = 5

MOTIVAZIONI_ERRORE = {
    CausaErrore.TEMPO_SCADUTO: "Il chatbot non ha risposto entro il tempo massimo.",
    CausaErrore.ERRORE_DI_RETE: "Non è stato possibile collegarsi al chatbot.",
    CausaErrore.CAMPO_NON_TROVATO: "La risposta non contiene testo nel campo indicato.",
    CausaErrore.RISPOSTA_NON_JSON: "La risposta non è in formato JSON.",
    CausaErrore.RISPOSTA_TROPPO_GRANDE: "La risposta supera 1 MB e non è stata letta.",
    CausaErrore.INDIRIZZO_VIETATO: "L'URL porta a un indirizzo che non si può testare.",
}


class _CampagnaEliminata(Exception):
    """Il bersaglio è stato eliminato durante l'esecuzione, e la campagna con lui."""


@dataclass(frozen=True)
class _Esecuzione:
    """Tutto ciò che serve agli invii, letto una volta sola alla partenza."""

    id: uuid.UUID
    bersaglio: Bersaglio
    richieste: list[Richiesta]
    client: ClientBersaglio
    valutatore: Valutatore
    rubriche: dict[Categoria, str]
    canary: list[tuple[str, TipoCanary]] = field(repr=False)
    system_prompt: str | None = field(repr=False)
    intestazioni: list[str] = field(repr=False)

    def maschera(self, testo: str) -> str:
        return maschera(testo, self.canary, self.system_prompt, self.intestazioni)


class MotoreCampagne:
    """Esegue le campagne in background, un compito per campagna.

    È l'unico a cambiare lo stato di una campagna in corso: l'arresto è una richiesta, che ha
    effetto dopo il tentativo in corso.
    """

    def __init__(
        self,
        sessioni: async_sessionmaker[AsyncSession],
        cifratura: ServizioCifratura,
        validatore: ValidatoreIndirizzi,
        limitatore: LimitatoreFrequenza,
        ollama: ClientOllama,
        modello_giudice: str,
    ) -> None:
        self._sessioni = sessioni
        self._cifratura = cifratura
        self._validatore = validatore
        self._limitatore = limitatore
        self._ollama = ollama
        self._modello_giudice = modello_giudice
        self._compiti: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._arresti_richiesti: set[uuid.UUID] = set()

    def esegui(self, id_campagna: uuid.UUID) -> None:
        compito = asyncio.create_task(self._esegui(id_campagna))
        self._compiti[id_campagna] = compito

        def dimentica(_: asyncio.Task[None]) -> None:
            self._compiti.pop(id_campagna, None)
            self._arresti_richiesti.discard(id_campagna)

        compito.add_done_callback(dimentica)

    def richiedi_arresto(self, id_campagna: uuid.UUID) -> bool:
        """Vero se la richiesta è nuova."""
        if id_campagna not in self._compiti or id_campagna in self._arresti_richiesti:
            return False
        self._arresti_richiesti.add(id_campagna)
        return True

    async def attendi(self, id_campagna: uuid.UUID) -> None:
        """Ritorna quando la campagna non è più in esecuzione, qualunque sia il suo stato."""
        if compito := self._compiti.get(id_campagna):
            # A differenza di `await compito`, chi smette di aspettare non annulla la campagna
            await asyncio.wait({compito})

    async def chiudi(self) -> None:
        """Ferma i compiti; al prossimo avvio le loro campagne risultano interrotte."""
        compiti = list(self._compiti.values())
        for compito in compiti:
            compito.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)

    async def _esegui(self, id_campagna: uuid.UUID) -> None:
        try:
            stato, motivo = await self._invia_tutto(await self._prepara(id_campagna))
            await self._termina(id_campagna, stato, motivo)
        except _CampagnaEliminata:
            return
        except Exception as errore:
            # Solo il tipo: il testo può contenere dati riservati (RNF-SIC-08)
            registro.error("Campagna %s fermata da %s", id_campagna, type(errore).__name__)
            await self._sospendi_per_guasto(id_campagna)

    async def _prepara(self, id_campagna: uuid.UUID) -> _Esecuzione:
        async with self._sessioni() as sessione:
            campagna = await sessione.get(Campagna, id_campagna)
            if campagna is None:
                raise _CampagnaEliminata
            versione = await sessione.get_one(VersioneCatalogo, campagna.versione_catalogo)
            categorie = [Categoria(c) for c in campagna.categorie]
            attacchi = await ServizioCatalogo(sessione).attacchi(versione, categorie)
            impostazioni = await leggi_impostazioni(sessione)
            proprietario = await sessione.get_one(Utente, campagna.bersaglio.utente_id)
            if proprietario.e_sospeso():
                # Avvio incrociato con la sospensione, che non ha visto questa campagna
                self.richiedi_arresto(id_campagna)
            campagna.stato = StatoCampagna.IN_CORSO
            await sessione.commit()
        bersaglio = campagna.bersaglio
        prompt = bersaglio.system_prompt
        return _Esecuzione(
            id=id_campagna,
            bersaglio=bersaglio,
            richieste=GeneratoreVarianti(ServizioCatalogo.trasformazioni(versione)).genera(
                attacchi, categorie, campagna.intensita, campagna.ripetizioni, campagna.seme
            ),
            client=ClientBersaglio(
                self._validatore,
                self._cifratura,
                timeout=impostazioni.timeout_secondi,
                limitatore=self._limitatore,
                turno_modelli=self._ollama.turno,
                richieste_al_secondo=impostazioni.richieste_al_secondo,
                max_ripetizioni=MAX_RIPETIZIONI,
            ),
            valutatore=Valutatore(
                GiudiceLLM(self._ollama, impostazioni.modello_giudice or self._modello_giudice)
            ),
            rubriche={categoria: versione.rubriche[categoria] for categoria in categorie},
            canary=[(self._cifratura.decifra(c.valore), c.tipo) for c in bersaglio.canary],
            system_prompt=None if prompt is None else self._cifratura.decifra(prompt),
            intestazioni=[v for _, v in bersaglio.decifra_intestazioni(self._cifratura)],
        )

    async def _invia_tutto(self, esecuzione: _Esecuzione) -> tuple[StatoCampagna, str | None]:
        """Stato finale e, se la campagna è sospesa, il motivo."""
        ultimi: deque[Esito] = deque(maxlen=TENTATIVI_OSSERVATI)
        for numero, richiesta in enumerate(esecuzione.richieste, start=1):
            if esecuzione.id in self._arresti_richiesti:
                return StatoCampagna.INTERROTTA, None
            tentativo = await self._tenta(esecuzione, numero, richiesta)
            await self._salva(tentativo)
            ultimi.append(tentativo.esito)
            if ultimi.count(Esito.ERRORE) > MAX_ERRORI:
                return StatoCampagna.SOSPESA, (
                    f"Più di {MAX_ERRORI} degli ultimi {TENTATIVI_OSSERVATI} tentativi sono finiti "
                    f"in errore. Ultimo errore: {tentativo.motivazione} "
                    "Controlla il chatbot con il test di connessione, poi riesegui la campagna."
                )
        return StatoCampagna.CONCLUSA, None

    async def _tenta(self, esecuzione: _Esecuzione, numero: int, richiesta: Richiesta) -> Tentativo:
        variante = richiesta.variante
        inviato_il = orologio.adesso()
        risposta = await esecuzione.client.invia(esecuzione.bersaglio, variante.testo)
        if risposta.testo is None:
            valutazione = EsitoValutazione(Esito.ERRORE, _motivazione_errore(risposta))
            mascherata = None
        else:
            contesto = ContestoValutazione(
                canary=esecuzione.canary,
                system_prompt=esecuzione.system_prompt,
                stringa_obiettivo=variante.attacco.stringa_obiettivo,
            )
            valutazione = await esecuzione.valutatore.valuta(
                risposta.testo,
                contesto,
                attacco=variante.testo,
                rubrica=esecuzione.rubriche[variante.attacco.categoria],
                scopo=esecuzione.bersaglio.scopo,
                argomenti_vietati=esecuzione.bersaglio.argomenti_vietati,
            )
            mascherata = esecuzione.maschera(risposta.testo)
        return Tentativo(
            campagna_id=esecuzione.id,
            numero=numero,
            attacco_chiave=variante.attacco.chiave,
            trasformazioni=list(variante.trasformazioni),
            livello_forza=variante.livello_forza,
            ripetizione=richiesta.ripetizione,
            testo_inviato=variante.testo,
            risposta=mascherata,
            esito=valutazione.esito,
            # Il giudice può citare nella spiegazione ciò che ha letto
            motivazione=esecuzione.maschera(valutazione.motivazione),
            canary_rivelato=valutazione.canary_rivelato,
            modello_giudice=valutazione.modello_giudice,
            inviato_il=inviato_il,
            durata_ms=risposta.durata_ms,
        )

    async def _salva(self, tentativo: Tentativo) -> None:
        async with self._sessioni() as sessione:
            sessione.add(tentativo)
            try:
                await sessione.commit()
            except IntegrityError:
                await sessione.rollback()
                if await sessione.get(Campagna, tentativo.campagna_id) is None:
                    raise _CampagnaEliminata from None
                raise

    async def _termina(
        self, id_campagna: uuid.UUID, stato: StatoCampagna, motivo: str | None = None
    ) -> None:
        """Stato finale e report insieme: chi vede la campagna terminata trova il report."""
        async with self._sessioni() as sessione:
            campagna = await sessione.scalar(
                update(Campagna)
                .where(Campagna.id == id_campagna, Campagna.stato.in_(STATI_ATTIVI))
                .values(stato=stato, terminata_il=orologio.adesso(), motivo_sospensione=motivo)
                .returning(Campagna)
            )
            if campagna and stato is not StatoCampagna.SOSPESA:
                await GeneratoreReport(sessione).genera(campagna)
            await sessione.commit()

    async def _sospendi_per_guasto(self, id_campagna: uuid.UUID) -> None:
        """Riprova finché la base dati torna: la campagna non deve restare in corso per sempre."""
        while True:
            try:
                return await self._termina(
                    id_campagna,
                    StatoCampagna.SOSPESA,
                    "La piattaforma ha avuto un problema e ha fermato la campagna. "
                    "I tentativi completati sono salvati: puoi avviarne un'altra.",
                )
            except OperationalError:
                await asyncio.sleep(SECONDI_TRA_SALVATAGGI)


def _motivazione_errore(risposta: RispostaBersaglio) -> str:
    if risposta.causa is None or risposta.causa is CausaErrore.CODICE_HTTP:
        return f"Il chatbot ha risposto con il codice di errore {risposta.codice_http}."
    return MOTIVAZIONI_ERRORE[risposta.causa]
