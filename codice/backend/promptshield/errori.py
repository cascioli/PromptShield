"""Forma unica degli errori dell'API: causa e azione possibile, mai dettagli interni."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pydantic_core import ErrorDetails
from starlette.exceptions import HTTPException

from promptshield.testo import scrivibile

registro = logging.getLogger(__name__)


class DettaglioErrore(BaseModel):
    codice: str
    messaggio: str
    campo: str | None = None


class RispostaErrore(BaseModel):
    errore: DettaglioErrore


class ErroreApplicazione(Exception):
    def __init__(
        self, stato_http: int, codice: str, messaggio: str, campo: str | None = None
    ) -> None:
        super().__init__(codice)
        self.stato_http = stato_http
        self.dettaglio = DettaglioErrore(codice=codice, messaggio=messaggio, campo=campo)


ERRORI_HTTP = {
    401: ("NON_AUTENTICATO", "Devi accedere per continuare. Vai alla pagina di accesso."),
    403: ("NON_CONSENTITO", "Il tuo account non può eseguire questa operazione."),
    404: ("NON_TROVATO", "La risorsa richiesta non esiste. Controlla l'indirizzo e riprova."),
    405: ("METODO_NON_CONSENTITO", "Questa operazione non è prevista per l'indirizzo richiesto."),
}

# Traduzioni dei controlli di Pydantic usati dagli schemi. I `ValueError` dei nostri validatori
# hanno già un testo per l'utente; le altre violazioni ricadono sul
# messaggio generico, perché quello originale è in inglese.
VIOLAZIONI = {
    "missing": "Il campo è obbligatorio.",
    "extra_forbidden": "Il campo non è previsto.",
    "json_invalid": "Il corpo della richiesta non è un JSON valido.",
    "string_too_short": "Il testo deve avere almeno {min_length} caratteri.",
    "string_too_long": "Il testo può avere al massimo {max_length} caratteri.",
    "too_short": "Indica almeno {min_length} elementi.",
    "too_long": "Puoi indicare al massimo {max_length} elementi.",
    "greater_than_equal": "Il valore deve essere almeno {ge}.",
    "greater_than": "Il valore deve essere maggiore di {gt}.",
    "less_than_equal": "Il valore può essere al massimo {le}.",
    "less_than": "Il valore deve essere minore di {lt}.",
    "int_parsing": "Il valore deve essere un numero intero.",
    "int_type": "Il valore deve essere un numero intero.",
    "int_from_float": "Il valore deve essere un numero intero.",
    "float_parsing": "Il valore deve essere un numero.",
    "bool_type": "Il valore deve essere vero o falso.",
    "email": "L'indirizzo email non è valido. Scrivilo nella forma nome@dominio.it.",
    "caratteri_non_ammessi": "Il testo contiene caratteri non ammessi. Riscrivilo e riprova.",
    "intestazioni": "Ogni intestazione deve avere un nome e un valore. Puoi indicarne fino a 50.",
    "canary": "Ogni canary deve avere un testo e un tipo tra quelli previsti. "
    "Puoi indicarne fino a 50.",
    "soglie_gravita": "Indica i tentativi minimi, un intero da 1 a 1000, e tre percentuali: "
    "Media maggiore di 0, Alta maggiore di Media, Critica maggiore di Alta e al massimo 100.",
    "categorie": "Scegli almeno una categoria tra quelle previste.",
    "enum": "Il valore non è tra quelli ammessi.",
    "literal_error": "Il valore non è tra quelli ammessi.",
}

# Al posto di "almeno 1 caratteri"
VIOLAZIONI_VUOTO = {
    "string_too_short": "Il campo non può essere vuoto.",
    "too_short": "Indica almeno un elemento.",
}


def spiega_violazione(violazione: ErrorDetails | dict[str, Any]) -> str:
    """Spiegazione in italiano di una voce di `ValidationError.errors()`."""
    contesto = violazione.get("ctx", {})
    tipo = violazione["type"]
    if tipo == "value_error":
        return str(contesto["error"])
    if contesto.get("min_length") == 1 and tipo in VIOLAZIONI_VUOTO:
        return VIOLAZIONI_VUOTO[tipo]
    modello = VIOLAZIONI.get(tipo)
    return (
        modello.format(**contesto) if modello else "Il valore non è valido. Correggilo e riprova."
    )


def _risposta(stato_http: int, dettaglio: DettaglioErrore) -> JSONResponse:
    return JSONResponse(RispostaErrore(errore=dettaglio).model_dump(), stato_http)


async def _errore_applicazione(_: Request, errore: ErroreApplicazione) -> JSONResponse:
    return _risposta(errore.stato_http, errore.dettaglio)


async def _errore_http(_: Request, errore: HTTPException) -> JSONResponse:
    codice, messaggio = ERRORI_HTTP.get(
        errore.status_code, ("RICHIESTA_RIFIUTATA", "La richiesta è stata rifiutata. Riprova.")
    )
    risposta = _risposta(errore.status_code, DettaglioErrore(codice=codice, messaggio=messaggio))
    risposta.headers.update(errore.headers or {})
    return risposta


async def _errore_validazione(_: Request, errore: RequestValidationError) -> JSONResponse:
    prima = errore.errors()[0]
    messaggio = spiega_violazione(prima)
    percorso = [str(parte) for parte in prima["loc"][1:]]
    campo = scrivibile(".".join(percorso)) if percorso and prima["type"] != "json_invalid" else None
    return _risposta(
        422, DettaglioErrore(codice="DATI_NON_VALIDI", messaggio=messaggio, campo=campo)
    )


async def _errore_imprevisto(richiesta: Request, errore: Exception) -> JSONResponse:
    # Solo tipo e percorso: il testo dell'eccezione può contenere dati riservati (RNF-SIC-08)
    registro.error(
        "Errore imprevisto %s in %s %s",
        type(errore).__name__,
        richiesta.method,
        richiesta.url.path,
    )
    return _risposta(
        500,
        DettaglioErrore(
            codice="ERRORE_INTERNO",
            messaggio="Si è verificato un problema nella piattaforma. Riprova tra qualche minuto.",
        ),
    )


def registra_gestori(app: FastAPI) -> None:
    app.exception_handler(ErroreApplicazione)(_errore_applicazione)
    app.exception_handler(HTTPException)(_errore_http)
    app.exception_handler(RequestValidationError)(_errore_validazione)
    app.exception_handler(Exception)(_errore_imprevisto)
