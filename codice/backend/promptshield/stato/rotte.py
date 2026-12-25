from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from promptshield.dipendenze import ConfigurazioneCorrente, Ollama, SessioneDB
from promptshield.impostazioni.servizio import leggi_impostazioni
from promptshield.ollama import OllamaNonRaggiungibile, con_etichetta

rotte = APIRouter(prefix="/stato", tags=["Stato"])


class StatoBaseDati(BaseModel):
    risponde: bool


class StatoOllama(BaseModel):
    risponde: bool
    modelli_mancanti: list[str]


class StatoServizi(BaseModel):
    base_dati: StatoBaseDati
    ollama: StatoOllama


@rotte.get("", summary="Stato di base dati e Ollama")
async def stato(
    sessione: SessioneDB, ollama: Ollama, configurazione: ConfigurazioneCorrente
) -> StatoServizi:
    base_dati = await _stato_base_dati(sessione)
    scelto = (await leggi_impostazioni(sessione)).modello_giudice if base_dati.risponde else None
    richiesti = [scelto or configurazione.modello_giudice, configurazione.modello_chatbot]
    return StatoServizi(base_dati=base_dati, ollama=await _stato_ollama(ollama, richiesti))


async def _stato_base_dati(sessione: SessioneDB) -> StatoBaseDati:
    try:
        await sessione.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return StatoBaseDati(risponde=False)
    return StatoBaseDati(risponde=True)


async def _stato_ollama(ollama: Ollama, richiesti: list[str]) -> StatoOllama:
    try:
        installati = await ollama.modelli()
    except OllamaNonRaggiungibile:
        return StatoOllama(risponde=False, modelli_mancanti=[])
    mancanti = [m for m in dict.fromkeys(richiesti) if con_etichetta(m) not in installati]
    return StatoOllama(risponde=True, modelli_mancanti=mancanti)
