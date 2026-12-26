from typing import Annotated

from fastapi import Depends, Header, HTTPException
from fastapi.security import APIKeyCookie

from promptshield.account.modelli import Amministratore, Sessione, Utente
from promptshield.account.servizio import ServizioAutenticazione
from promptshield.dipendenze import SessioneDB

# Il prefisso __Host- vincola il cookie a HTTPS, a questo host e a tutto il sito
NOME_COOKIE = "__Host-sessione"

_cookie_sessione = APIKeyCookie(
    name=NOME_COOKIE, scheme_name="Sessione", description="Aperta dall'accesso", auto_error=False
)


async def _sessione_corrente(
    db: SessioneDB,
    token: Annotated[str | None, Depends(_cookie_sessione)],
    automatica: Annotated[
        bool,
        Header(
            alias="X-Aggiornamento-Automatico",
            description="Vero se la richiesta parte dalla pagina e non dall'utente: non rinnova "
            "la sessione",
        ),
    ] = False,
) -> Sessione:
    sessione = (
        await ServizioAutenticazione(db).riprendi(token, automatica=automatica) if token else None
    )
    if sessione is None:
        raise HTTPException(401)
    return sessione


SessioneCorrente = Annotated[Sessione, Depends(_sessione_corrente)]


def _utente_corrente(sessione: SessioneCorrente) -> Utente:
    return sessione.utente


UtenteCorrente = Annotated[Utente, Depends(_utente_corrente)]


def _amministratore_corrente(utente: UtenteCorrente) -> Amministratore:
    if not isinstance(utente, Amministratore):
        raise HTTPException(403)
    return utente


AmministratoreCorrente = Annotated[Amministratore, Depends(_amministratore_corrente)]
