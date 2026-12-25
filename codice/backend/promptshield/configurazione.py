from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Configurazione(BaseSettings):
    """Valori letti dalle variabili d'ambiente, che Compose prende dal file `.env`."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Base dati
    database_url: str

    # Ollama
    ollama_url: str = "http://ollama:11434"
    modello_giudice: str
    modello_chatbot: str

    # Catalogo degli attacchi
    cartella_catalogo: Path = Path("catalogo")


@lru_cache
def leggi_configurazione() -> Configurazione:
    return Configurazione()
