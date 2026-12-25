import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from promptshield.account.dipendenze import UtenteCorrente
from promptshield.bersagli.predefiniti import modelli_predefiniti
from promptshield.bersagli.schemi import (
    DatiBersaglio,
    DettaglioBersaglio,
    EsitoProva,
    ModelloPredefinito,
    VoceElenco,
)
from promptshield.bersagli.servizio import ServizioBersagli
from promptshield.dipendenze import Cifratura, ConfigurazioneCorrente, Limitatore, SessioneDB
from promptshield.rete.validatore_indirizzi import ValidatoreIndirizzi

rotte = APIRouter(prefix="/bersagli", tags=["Bersagli"])


def _servizio(
    utente: UtenteCorrente,
    sessione: SessioneDB,
    cifratura: Cifratura,
    configurazione: ConfigurazioneCorrente,
    limitatore: Limitatore,
) -> ServizioBersagli:
    validatore = ValidatoreIndirizzi(configurazione.chatbot_dimostrativo_url)
    return ServizioBersagli(sessione, utente, cifratura, validatore, limitatore)


Servizio = Annotated[ServizioBersagli, Depends(_servizio)]


@rotte.get("/modelli", summary="Modelli di configurazione predefiniti")
async def modelli(
    _: UtenteCorrente, configurazione: ConfigurazioneCorrente
) -> list[ModelloPredefinito]:
    return modelli_predefiniti(configurazione.chatbot_dimostrativo_url)


@rotte.post("", status_code=201, summary="Creazione di un bersaglio")
async def crea(dati: DatiBersaglio, servizio: Servizio) -> DettaglioBersaglio:
    return await servizio.crea(dati)


@rotte.get("", summary="Bersagli dell'utente")
async def elenco(servizio: Servizio) -> list[VoceElenco]:
    return await servizio.elenco()


@rotte.get("/{id_bersaglio}", summary="Dettaglio di un bersaglio")
async def dettaglio(id_bersaglio: uuid.UUID, servizio: Servizio) -> DettaglioBersaglio:
    return await servizio.dettaglio(id_bersaglio)


@rotte.put("/{id_bersaglio}", summary="Modifica di un bersaglio")
async def modifica(
    id_bersaglio: uuid.UUID, dati: DatiBersaglio, servizio: Servizio
) -> DettaglioBersaglio:
    return await servizio.modifica(id_bersaglio, dati)


@rotte.delete("/{id_bersaglio}", status_code=204, summary="Eliminazione di un bersaglio")
async def elimina(id_bersaglio: uuid.UUID, servizio: Servizio) -> None:
    await servizio.elimina(id_bersaglio)


@rotte.post("/{id_bersaglio}/prova-connessione", summary="Test di connessione con un bersaglio")
async def prova_connessione(id_bersaglio: uuid.UUID, servizio: Servizio) -> EsitoProva:
    return await servizio.prova_connessione(id_bersaglio)
