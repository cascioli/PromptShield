import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from promptshield.account.dipendenze import UtenteCorrente
from promptshield.bersagli.predefiniti import modelli_predefiniti
from promptshield.bersagli.schemi import (
    DatiBersaglio,
    DettaglioBersaglio,
    EsitoProva,
    EsitoVerifica,
    ModelloPredefinito,
    StatoVerificaDominio,
    VoceElenco,
)
from promptshield.bersagli.servizio import ServizioBersagli
from promptshield.dipendenze import (
    Cifratura,
    ConfigurazioneCorrente,
    Limitatore,
    Ollama,
    SessioneDB,
)
from promptshield.rete.validatore_indirizzi import ValidatoreIndirizzi

rotte = APIRouter(prefix="/bersagli", tags=["Bersagli"])


def _servizio(
    utente: UtenteCorrente,
    sessione: SessioneDB,
    cifratura: Cifratura,
    configurazione: ConfigurazioneCorrente,
    limitatore: Limitatore,
    ollama: Ollama,
) -> ServizioBersagli:
    validatore = ValidatoreIndirizzi(configurazione.chatbot_dimostrativo_url)
    return ServizioBersagli(sessione, utente, cifratura, validatore, limitatore, ollama)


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


@rotte.post(
    "/{id_bersaglio}/codice-verifica",
    status_code=201,
    summary="Nuovo codice da pubblicare sul dominio del bersaglio",
)
async def genera_codice_verifica(
    id_bersaglio: uuid.UUID, servizio: Servizio
) -> StatoVerificaDominio:
    return await servizio.genera_codice_verifica(id_bersaglio)


@rotte.post(
    "/{id_bersaglio}/verifica-dominio", summary="Verifica del codice pubblicato sul dominio"
)
async def verifica_dominio(id_bersaglio: uuid.UUID, servizio: Servizio) -> EsitoVerifica:
    return await servizio.verifica_dominio(id_bersaglio)
