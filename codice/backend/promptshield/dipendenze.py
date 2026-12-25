from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.basedati import sessione_db
from promptshield.cifratura import ServizioCifratura
from promptshield.configurazione import Configurazione
from promptshield.ollama import ClientOllama


def _configurazione(richiesta: Request) -> Configurazione:
    return cast(Configurazione, richiesta.app.state.configurazione)


def _ollama(richiesta: Request) -> ClientOllama:
    return cast(ClientOllama, richiesta.app.state.ollama)


def _cifratura(richiesta: Request) -> ServizioCifratura:
    return cast(ServizioCifratura, richiesta.app.state.cifratura)


Cifratura = Annotated[ServizioCifratura, Depends(_cifratura)]
ConfigurazioneCorrente = Annotated[Configurazione, Depends(_configurazione)]
Ollama = Annotated[ClientOllama, Depends(_ollama)]
SessioneDB = Annotated[AsyncSession, Depends(sessione_db)]
