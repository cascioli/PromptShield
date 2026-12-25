from fastapi import APIRouter, Response

from promptshield.account.dipendenze import NOME_COOKIE, SessioneCorrente, UtenteCorrente
from promptshield.account.modelli import Utente
from promptshield.account.schemi import (
    ContattoInformativa,
    Credenziali,
    DatiRegistrazione,
    DatiUtente,
)
from promptshield.account.servizio import ServizioAutenticazione
from promptshield.dipendenze import ConfigurazioneCorrente, SessioneDB

rotte = APIRouter(prefix="/account", tags=["Account"])

TITOLARE = "Gruppo 32, progetto didattico"


@rotte.post("/registrazione", status_code=201, response_model=DatiUtente, summary="Registrazione")
async def registrazione(dati: DatiRegistrazione, sessione: SessioneDB) -> Utente:
    return await ServizioAutenticazione(sessione).registra(
        dati.email, dati.password.get_secret_value(), dati.accetta_termini
    )


@rotte.post("/accesso", response_model=DatiUtente, summary="Accesso con email e password")
async def accesso(credenziali: Credenziali, sessione: SessioneDB, risposta: Response) -> Utente:
    utente, token = await ServizioAutenticazione(sessione).autentica(
        credenziali.email, credenziali.password.get_secret_value()
    )
    risposta.set_cookie(NOME_COOKIE, token, secure=True, httponly=True, samesite="strict")
    return utente


@rotte.post("/uscita", status_code=204, summary="Fine della sessione")
async def uscita(corrente: SessioneCorrente, sessione: SessioneDB, risposta: Response) -> None:
    await ServizioAutenticazione(sessione).termina(corrente)
    risposta.delete_cookie(NOME_COOKIE, secure=True, httponly=True, samesite="strict")


@rotte.get("/corrente", response_model=DatiUtente, summary="Utente della sessione")
async def corrente(utente: UtenteCorrente) -> Utente:
    return utente


@rotte.get("/contatto", summary="Titolare e contatto dell'informativa sulla privacy")
async def contatto(configurazione: ConfigurazioneCorrente) -> ContattoInformativa:
    return ContattoInformativa(titolare=TITOLARE, contatto=configurazione.contatto_informativa)
