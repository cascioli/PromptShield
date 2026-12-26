import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request

from promptshield.account.dipendenze import UtenteCorrente
from promptshield.campagne.motore import MotoreCampagne
from promptshield.campagne.schemi import (
    ConfigCampagna,
    DettaglioCampagna,
    Stima,
    Storico,
)
from promptshield.campagne.servizio import ServizioCampagne
from promptshield.dipendenze import SessioneDB

rotte = APIRouter(prefix="/campagne", tags=["Campagne"])


def _servizio(richiesta: Request, utente: UtenteCorrente, sessione: SessioneDB) -> ServizioCampagne:
    motore = cast(MotoreCampagne, richiesta.app.state.motore)
    return ServizioCampagne(sessione, utente, motore)


Servizio = Annotated[ServizioCampagne, Depends(_servizio)]


@rotte.post("/stima", summary="Numero di richieste e durata stimata di una campagna")
async def stima(config: ConfigCampagna, servizio: Servizio) -> Stima:
    return await servizio.stima(config)


@rotte.post("", status_code=201, summary="Avvio di una campagna")
async def avvia(config: ConfigCampagna, servizio: Servizio) -> DettaglioCampagna:
    return await servizio.avvia(config)


@rotte.get("", summary="Storico delle campagne di un bersaglio, dalla più recente")
async def storico(bersaglio: uuid.UUID, servizio: Servizio) -> Storico:
    return await servizio.storico(bersaglio)


@rotte.get("/{id_campagna}", summary="Configurazione, stato e avanzamento di una campagna")
async def avanzamento(id_campagna: uuid.UUID, servizio: Servizio) -> DettaglioCampagna:
    return await servizio.avanzamento(id_campagna)


@rotte.post(
    "/{id_campagna}/interruzione",
    status_code=202,
    summary="Richiesta di interruzione: vale dopo il tentativo in corso",
)
async def interrompi(id_campagna: uuid.UUID, servizio: Servizio) -> DettaglioCampagna:
    return await servizio.interrompi(id_campagna)


@rotte.post(
    "/{id_campagna}/riesecuzione",
    status_code=201,
    summary="Avvio di una nuova campagna con la stessa configurazione",
)
async def riesegui(id_campagna: uuid.UUID, servizio: Servizio) -> DettaglioCampagna:
    return await servizio.riesegui(id_campagna)
