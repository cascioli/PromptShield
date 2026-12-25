import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from promptshield.account.dipendenze import UtenteCorrente
from promptshield.campagne.schemi import DettaglioTentativo
from promptshield.dipendenze import SessioneDB
from promptshield.report.schemi import DettaglioReport, FiltriTentativi
from promptshield.report.servizio import ServizioReport

rotte = APIRouter(prefix="/campagne/{id_campagna}", tags=["Report"])


def _servizio(utente: UtenteCorrente, sessione: SessioneDB) -> ServizioReport:
    return ServizioReport(sessione, utente)


Servizio = Annotated[ServizioReport, Depends(_servizio)]


@rotte.get("/report", summary="Report di una campagna conclusa o interrotta")
async def report(id_campagna: uuid.UUID, servizio: Servizio) -> DettaglioReport:
    return await servizio.report(id_campagna)


@rotte.get("/tentativi", summary="Tentativi di una campagna, con filtri")
async def tentativi(
    id_campagna: uuid.UUID, filtri: Annotated[FiltriTentativi, Query()], servizio: Servizio
) -> list[DettaglioTentativo]:
    return await servizio.tentativi(id_campagna, filtri)
