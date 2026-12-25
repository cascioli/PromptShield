import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from promptshield.account.dipendenze import UtenteCorrente
from promptshield.campagne.schemi import DettaglioTentativo
from promptshield.dipendenze import SessioneDB
from promptshield.report.schemi import (
    Confronto,
    CorrezioneEsito,
    DettaglioReport,
    FiltriTentativi,
)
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


@rotte.put(
    "/tentativi/{numero}/esito",
    summary="Correzione dell'esito di un tentativo, con il report ricalcolato",
)
async def correggi_esito(
    id_campagna: uuid.UUID, numero: int, corpo: CorrezioneEsito, servizio: Servizio
) -> DettaglioReport:
    return await servizio.correggi_esito(id_campagna, numero, corpo.esito)


@rotte.get(
    "/pdf",
    summary="Report in PDF, con tutti i tentativi",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def pdf(id_campagna: uuid.UUID, servizio: Servizio) -> Response:
    return Response(
        await servizio.pdf(id_campagna),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report-{id_campagna}.pdf"'},
    )


@rotte.get("/confronto", summary="Confronto con un'altra campagna dello stesso bersaglio")
async def confronto(
    id_campagna: uuid.UUID,
    altra: Annotated[uuid.UUID, Query(alias="con", description="L'altra campagna")],
    servizio: Servizio,
) -> Confronto:
    return await servizio.confronta(id_campagna, altra)
