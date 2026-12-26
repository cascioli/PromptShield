import base64
import binascii
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ErroreConfigurazione(Exception):
    """Valore mancante o non valido: il messaggio dice quale variabile correggere."""


class Configurazione(BaseSettings):
    """Valori letti dalle variabili d'ambiente, che Compose prende dal file `.env`."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # Base dati
    database_url: str

    # Ollama
    ollama_url: str = "http://ollama:11434"
    modello_giudice: str
    modello_chatbot: str

    # Catalogo degli attacchi
    cartella_catalogo: Path = Path("catalogo")

    # Chatbot dimostrativo: è l'unico indirizzo interno ammesso come bersaglio
    chatbot_dimostrativo_url: str = "http://chatbot:8000/chat"

    # Account: il primo amministratore è creato all'avvio, se non esiste già
    amministratore_email: str | None = None
    amministratore_password: SecretStr | None = None
    contatto_informativa: str = ""

    # Email di recupero della password: nell'installazione arrivano alla casella di prova locale
    indirizzo_pubblico: str = "https://localhost"
    smtp_host: str = "posta"
    smtp_porta: int = 1025
    email_mittente: str = "promptshield@localhost"

    # Bersagli: chiave AES-256, 32 byte in base64
    chiave_cifratura: str = Field(default="", repr=False)

    @field_validator("chiave_cifratura")
    @classmethod
    def _chiave_di_32_byte(cls, valore: str) -> str:
        # Vuota è ammessa: il chatbot dimostrativo non la usa e la piattaforma la chiede all'avvio
        if not valore:
            return valore
        try:
            lunghezza = len(base64.b64decode(valore, validate=True))
        except binascii.Error:
            lunghezza = None
        if lunghezza != 32:
            raise ValueError("deve essere di 32 byte in base64: openssl rand -base64 32")
        return valore


@lru_cache
def leggi_configurazione() -> Configurazione:
    return Configurazione()
