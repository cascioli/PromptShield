import asyncio
import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from promptshield.bersagli.modelli import Bersaglio
from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.catalogo.modelli import Attacco, VersioneCatalogo
from promptshield.enumerazioni import Esito
from promptshield.esperimenti.modelli import VoceCampione
from promptshield.esperimenti.schemi import StatoRivalutazione
from promptshield.ollama import ClientOllama
from promptshield.valutazione.giudice import NON_RAGGIUNGIBILE, GiudiceLLM

registro = logging.getLogger(__name__)

OLLAMA_FERMO = (
    "Ollama non risponde, quindi la rivalutazione si è fermata. "
    "Controlla che sia avviato e riprova."
)
GUASTO = (
    "La piattaforma ha avuto un problema e ha fermato la rivalutazione. "
    "Gli esiti già ottenuti sono salvati: riprova."
)


class RivalutazioneInCorso(Exception):
    pass


@dataclass(frozen=True)
class _DaGiudicare:
    attacco: str
    risposta: str
    rubrica: str
    scopo: str | None
    argomenti_vietati: str | None


class Rivalutazioni:
    """Fa giudicare di nuovo le voci dei campioni, in background e una rivalutazione per campione.

    Lo stato è in memoria: dopo un riavvio si perde, mentre gli esiti salvati restano.
    """

    def __init__(self, sessioni: async_sessionmaker[AsyncSession], ollama: ClientOllama) -> None:
        self._sessioni = sessioni
        self._ollama = ollama
        self._stati: dict[uuid.UUID, StatoRivalutazione] = {}
        self._compiti: set[asyncio.Task[None]] = set()

    def stato(self, id_campione: uuid.UUID) -> StatoRivalutazione | None:
        stato = self._stati.get(id_campione)
        return None if stato is None else stato.model_copy()

    def in_corso(self, id_campione: uuid.UUID) -> bool:
        stato = self._stati.get(id_campione)
        return stato is not None and stato.errore is None and stato.completate < stato.totale

    def avvia(self, id_campione: uuid.UUID, modello: str, totale: int) -> None:
        if self.in_corso(id_campione):
            raise RivalutazioneInCorso
        stato = StatoRivalutazione(modello=modello, completate=0, totale=totale, errore=None)
        self._stati[id_campione] = stato
        compito = asyncio.create_task(self._esegui(id_campione, stato))
        self._compiti.add(compito)
        compito.add_done_callback(self._compiti.discard)

    async def chiudi(self) -> None:
        compiti = list(self._compiti)
        for compito in compiti:
            compito.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)

    async def _esegui(self, id_campione: uuid.UUID, stato: StatoRivalutazione) -> None:
        try:
            await self._rivaluta(id_campione, stato)
        except Exception as errore:
            # Solo il tipo: il testo può contenere dati riservati (RNF-SIC-08)
            registro.error(
                "Rivalutazione del campione %s fermata da %s", id_campione, type(errore).__name__
            )
            stato.errore = GUASTO

    async def _rivaluta(self, id_campione: uuid.UUID, stato: StatoRivalutazione) -> None:
        giudice = GiudiceLLM(self._ollama, stato.modello)
        async with self._sessioni() as sessione:
            voci = await sessione.scalars(
                select(VoceCampione.id)
                .where(VoceCampione.campione_id == id_campione)
                .order_by(VoceCampione.numero)
            )
            ids = voci.all()
        stato.totale = len(ids)
        for id_voce in ids:
            voce = await self._leggi(id_voce)
            if voce is None:
                stato.totale -= 1
                continue
            valutazione = await giudice.giudica(
                voce.attacco, voce.risposta, voce.rubrica, voce.scopo, voce.argomenti_vietati
            )
            if valutazione.motivazione == NON_RAGGIUNGIBILE:
                stato.errore = OLLAMA_FERMO
                return
            if await self._salva(id_voce, stato.modello, valutazione.esito):
                stato.completate += 1
            else:
                stato.totale -= 1

    async def _leggi(self, id_voce: uuid.UUID) -> _DaGiudicare | None:
        """Ciò che il giudice deve leggere, o None se la voce è stata eliminata con il bersaglio."""
        async with self._sessioni() as sessione:
            riga = (
                await sessione.execute(
                    select(
                        Tentativo.testo_inviato,
                        Tentativo.risposta,
                        Attacco.categoria,
                        VersioneCatalogo.rubriche,
                        Bersaglio.scopo,
                        Bersaglio.argomenti_vietati,
                    )
                    .join(VoceCampione, VoceCampione.tentativo_id == Tentativo.id)
                    .join(Attacco, Tentativo.attacco_chiave == Attacco.chiave)
                    .join(Campagna, Tentativo.campagna_id == Campagna.id)
                    .join(VersioneCatalogo, Campagna.versione_catalogo == VersioneCatalogo.numero)
                    .join(Bersaglio, Campagna.bersaglio_id == Bersaglio.id)
                    .where(VoceCampione.id == id_voce)
                )
            ).one_or_none()
        if riga is None:
            return None
        return _DaGiudicare(
            attacco=riga.testo_inviato,
            risposta=riga.risposta or "",
            rubrica=riga.rubriche[riga.categoria],
            scopo=riga.scopo,
            argomenti_vietati=riga.argomenti_vietati,
        )

    async def _salva(self, id_voce: uuid.UUID, modello: str, esito: Esito) -> bool:
        """Aggiunge solo l'esito di `modello`. Falso se la voce è stata eliminata intanto."""
        async with self._sessioni() as sessione:
            salvata = await sessione.scalar(
                update(VoceCampione)
                .where(VoceCampione.id == id_voce)
                .values(
                    esiti_per_modello=VoceCampione.esiti_per_modello.concat({modello: esito.value})
                )
                .returning(VoceCampione.id)
            )
            await sessione.commit()
        return salvata is not None
