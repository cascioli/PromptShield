from fastapi import APIRouter, BackgroundTasks, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from promptshield.account.dipendenze import NOME_COOKIE, SessioneCorrente, UtenteCorrente
from promptshield.account.modelli import Utente
from promptshield.account.posta import PostaRecupero
from promptshield.account.schemi import (
    ConfermaPassword,
    ContattoInformativa,
    Credenziali,
    DatiRegistrazione,
    DatiUtente,
    NuovaPassword,
    RecuperoRichiesto,
    RichiestaRecupero,
)
from promptshield.account.servizio import ServizioAutenticazione
from promptshield.dipendenze import ConfigurazioneCorrente, SessioneDB
from promptshield.impostazioni.servizio import leggi_impostazioni

rotte = APIRouter(prefix="/account", tags=["Account"])

TITOLARE = "Gruppo 32, progetto didattico"


def _togli_cookie(risposta: Response) -> None:
    risposta.delete_cookie(NOME_COOKIE, secure=True, httponly=True, samesite="strict")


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
    _togli_cookie(risposta)


@rotte.post("/recupero", status_code=202, summary="Email con il link per una nuova password")
async def recupero(
    dati: RichiestaRecupero,
    richiesta: Request,
    configurazione: ConfigurazioneCorrente,
    in_seguito: BackgroundTasks,
) -> RecuperoRichiesto:
    # Tutto avviene dopo la risposta: né il testo né la durata rivelano se l'email è registrata
    in_seguito.add_task(
        _recupera, richiesta.app.state.sessioni, dati.email, PostaRecupero(configurazione)
    )
    return RecuperoRichiesto(
        messaggio="Se l'indirizzo è registrato, riceverai un'email con un link valido 30 minuti. "
        "Se non arriva, controlla l'indirizzo e riprova."
    )


async def _recupera(
    sessioni: async_sessionmaker[AsyncSession], email: str, posta: PostaRecupero
) -> None:
    async with sessioni() as sessione:
        await ServizioAutenticazione(sessione).recupera_password(email, posta)


@rotte.post("/reimpostazione", status_code=204, summary="Nuova password con il link ricevuto")
async def reimpostazione(dati: NuovaPassword, sessione: SessioneDB) -> None:
    await ServizioAutenticazione(sessione).reimposta_password(
        dati.token.get_secret_value(), dati.password.get_secret_value()
    )


@rotte.post("/eliminazione", status_code=204, summary="Eliminazione dell'account e dei suoi dati")
async def eliminazione(
    conferma: ConfermaPassword, utente: UtenteCorrente, sessione: SessioneDB, risposta: Response
) -> None:
    await ServizioAutenticazione(sessione).elimina_account(
        utente, conferma.password.get_secret_value()
    )
    _togli_cookie(risposta)


@rotte.get("/corrente", response_model=DatiUtente, summary="Utente della sessione")
async def corrente(utente: UtenteCorrente) -> Utente:
    return utente


@rotte.get(
    "/contatto",
    summary="Titolare, contatto e durata di conservazione per l'informativa sulla privacy",
)
async def contatto(
    configurazione: ConfigurazioneCorrente, sessione: SessioneDB
) -> ContattoInformativa:
    return ContattoInformativa(
        titolare=TITOLARE,
        contatto=configurazione.contatto_informativa,
        giorni_conservazione=(await leggi_impostazioni(sessione)).giorni_conservazione,
    )
