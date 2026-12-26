import uuid
from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    Secret,
    SecretStr,
    StringConstraints,
)
from pydantic_core import PydanticCustomError

LUNGHEZZA_MINIMA_PASSWORD = 12
LUNGHEZZA_MASSIMA_PASSWORD = 128


def normalizza_email(testo: str) -> str | None:
    """Forma unica dell'email, senza distinguere maiuscole. None se l'indirizzo non è valido."""
    try:
        return validate_email(testo.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def _email_valida(testo: str) -> str:
    if (email := normalizza_email(testo)) is None:
        raise PydanticCustomError("email", "Email non valida")
    return email


Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254),
    AfterValidator(_email_valida),
]
PasswordNuova = Secret[
    Annotated[
        str, Field(min_length=LUNGHEZZA_MINIMA_PASSWORD, max_length=LUNGHEZZA_MASSIMA_PASSWORD)
    ]
]


class DatiRegistrazione(BaseModel):
    email: Email
    password: PasswordNuova
    accetta_termini: bool = Field(default=False, strict=True)


class Credenziali(BaseModel):
    email: str = Field(max_length=320)
    password: Secret[Annotated[str, Field(max_length=1024)]]


class RichiestaRecupero(BaseModel):
    email: str = Field(max_length=320)


class RecuperoRichiesto(BaseModel):
    messaggio: str


class NuovaPassword(BaseModel):
    token: SecretStr
    password: PasswordNuova


class ConfermaPassword(BaseModel):
    password: Secret[Annotated[str, Field(max_length=1024)]]


class DatiUtente(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    ruolo: Literal["UTENTE", "AMMINISTRATORE"]


class ContattoInformativa(BaseModel):
    titolare: str
    contatto: str
    giorni_conservazione: int
