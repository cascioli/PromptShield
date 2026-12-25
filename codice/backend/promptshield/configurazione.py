from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ErroreConfigurazione(Exception):
    """Valore mancante o non valido: il messaggio dice quale variabile correggere."""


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

    # Chatbot dimostrativo: indirizzo interno usato dai bersagli di prova
    chatbot_dimostrativo_url: str = "http://chatbot:8000/chat"

    # Account: il primo amministratore è creato all'avvio, se non esiste già
    amministratore_email: str | None = None
    amministratore_password: SecretStr | None = None
    contatto_informativa: str = ""


@lru_cache
def leggi_configurazione() -> Configurazione:
    return Configurazione()
