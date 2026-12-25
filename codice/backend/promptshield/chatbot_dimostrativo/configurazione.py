from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurazioneChatbot(BaseSettings):
    """Valori del chatbot dimostrativo: nessuna base dati, nessuna chiave di cifratura."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_url: str = "http://ollama:11434"
    modello_chatbot: str
    temperatura_chatbot: float = Field(default=0.7, ge=0, le=2)
    codice_verifica_dominio: str = ""
    # Configurazione delle difese salvata dall'amministratore: senza file, nessuna difesa
    file_difese: Path | None = None
