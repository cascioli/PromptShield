import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from promptshield.campagne.modelli import Tentativo
from promptshield.campagne.schemi import DettaglioTentativo
from promptshield.campagne.servizio import carica_campagna, descrivi_campagna
from promptshield.catalogo.modelli import Attacco, SchedaCategoria
from promptshield.enumerazioni import StatoCampagna
from promptshield.errori import ErroreApplicazione
from promptshield.report.modelli import Report
from promptshield.report.schemi import DettaglioReport, FiltriTentativi


class ServizioReport:
    def __init__(self, sessione: AsyncSession, utente: Utente) -> None:
        self._db = sessione
        self._utente = utente

    async def report(self, id_campagna: uuid.UUID) -> DettaglioReport:
        campagna = await carica_campagna(self._db, self._utente, id_campagna)
        report = await self._db.get(Report, campagna.id)
        if report is None:
            raise ErroreApplicazione(
                409,
                "REPORT_NON_DISPONIBILE",
                "La campagna è stata sospesa, quindi non ha un report. "
                "Risolvi il problema indicato, poi avviane un'altra."
                if campagna.stato is StatoCampagna.SOSPESA
                else "La campagna non è ancora finita. "
                "Attendi che termini, oppure interrompila per avere subito il report.",
            )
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
