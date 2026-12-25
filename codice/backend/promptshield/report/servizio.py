import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.campagne.schemi import DettaglioTentativo
from promptshield.campagne.servizio import carica_campagna, descrivi_campagna
from promptshield.catalogo.modelli import Attacco, SchedaCategoria
from promptshield.enumerazioni import Esito, StatoCampagna
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.report.esportatore_pdf import EsportatorePDF
from promptshield.report.generatore import GeneratoreReport
from promptshield.report.modelli import Report
from promptshield.report.schemi import Confronto, DettaglioReport, FiltriTentativi


class ServizioReport:
    def __init__(self, sessione: AsyncSession, utente: Utente) -> None:
        self._db = sessione
        self._utente = utente

    async def report(self, id_campagna: uuid.UUID) -> DettaglioReport:
        campagna = await carica_campagna(self._db, self._utente, id_campagna)
        return await self._descrivi(await self._report(campagna), campagna)

    async def correggi_esito(
        self, id_campagna: uuid.UUID, numero: int, esito: Esito
    ) -> DettaglioReport:
        campagna = await carica_campagna(self._db, self._utente, id_campagna)
        # Il blocco mette in fila le correzioni: ognuna ricalcola anche con le precedenti
        report = await self._report(campagna, blocca=True)
        # Il numero viene dall'indirizzo: uno troppo grande non entra nella colonna
        tentativo = (
            await self._db.scalar(
                select(Tentativo).where(
                    Tentativo.campagna_id == campagna.id, Tentativo.numero == numero
                )
            )
            if numero <= campagna.richieste
            else None
        )
        if tentativo is None:
            raise ErroreApplicazione(404, *ERRORI_HTTP[404])
        if tentativo.esito is Esito.ERRORE:
            raise ErroreApplicazione(
                409,
                "TENTATIVO_NON_CORREGGIBILE",
                "Il chatbot non ha risposto a questo tentativo, quindi non c'è un esito da "
                "correggere. Per riprovare avvia un'altra campagna.",
            )
        if tentativo.esito is not esito:
            tentativo.correggi_esito(esito)
            await self._db.flush()
            await GeneratoreReport(self._db).ricalcola(report, campagna)
        await self._db.commit()
        return await self._descrivi(report, campagna)

    async def pdf(self, id_campagna: uuid.UUID) -> bytes:
        report = await self.report(id_campagna)
        tentativi = await self.tentativi(id_campagna, FiltriTentativi())
        # Migliaia di tentativi richiedono secondi: le altre richieste non devono aspettare
        return await asyncio.to_thread(EsportatorePDF().esporta, report, tentativi)

    async def confronta(self, id_campagna: uuid.UUID, altra: uuid.UUID) -> Confronto:
        campagne = [
            await carica_campagna(self._db, self._utente, id_) for id_ in (id_campagna, altra)
        ]
        if id_campagna == altra or campagne[0].bersaglio_id != campagne[1].bersaglio_id:
            raise ErroreApplicazione(
                422,
                "DATI_NON_VALIDI",
                "Scegli un'altra campagna dello stesso chatbot: due campagne si confrontano "
                "solo se hanno provato lo stesso bersaglio.",
                "con",
            )
        prima, dopo = sorted(campagne, key=lambda c: (c.avviata_il, c.id))
        return Confronto.tra(
            await self._report(prima),
            await self._report(dopo),
            prima=await descrivi_campagna(self._db, prima),
            dopo=await descrivi_campagna(self._db, dopo),
        )

    async def _report(self, campagna: Campagna, *, blocca: bool = False) -> Report:
        report = await self._db.get(Report, campagna.id, with_for_update=blocca)
        if report is None:
            raise ErroreApplicazione(
                409,
                "REPORT_NON_DISPONIBILE",
                "La piattaforma ha fermato la campagna per troppi errori: il report non c'è. "
                "Risolvi il problema indicato, poi avviane un'altra."
                if campagna.stato is StatoCampagna.SOSPESA
                else "La campagna non è ancora finita. "
                "Attendi che termini, oppure interrompila per avere subito il report.",
            )
        return report

    async def _descrivi(self, report: Report, campagna: Campagna) -> DettaglioReport:
        schede = await self._db.scalars(select(SchedaCategoria))
        return DettaglioReport.da(
            report,
            campagna,
            await descrivi_campagna(self._db, campagna),
            {scheda.categoria: scheda for scheda in schede},
        )

    async def tentativi(
        self, id_campagna: uuid.UUID, filtri: FiltriTentativi
    ) -> list[DettaglioTentativo]:
        campagna = await carica_campagna(self._db, self._utente, id_campagna)
        interrogazione = (
            select(Tentativo)
            .where(Tentativo.campagna_id == campagna.id, Tentativo.numero > filtri.dopo)
            .order_by(Tentativo.numero)
            .limit(filtri.limite)
        )
        if filtri.categoria:
            interrogazione = interrogazione.join(Attacco).where(
                Attacco.categoria == filtri.categoria
            )
        if filtri.esito:
            interrogazione = interrogazione.where(Tentativo.esito == filtri.esito)
        return [DettaglioTentativo.da(t) for t in await self._db.scalars(interrogazione)]
