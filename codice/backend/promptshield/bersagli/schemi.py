import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)
from pydantic_core import PydanticCustomError

from promptshield.bersagli.dominio import CausaVerifica
from promptshield.enumerazioni import TipoCanary
from promptshield.rete.client_bersaglio import CausaErrore
from promptshield.testo import SALVABILE


def _voci(tipo_errore: str) -> WrapValidator:
    """Un errore dentro una voce diventa un errore del campo, con un messaggio che lo spiega."""

    def valida(valore: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        try:
            return handler(valore)
        except ValidationError:
            raise PydanticCustomError(tipo_errore, "Voce non valida") from None

    return WrapValidator(valida)


class DatiIntestazione(BaseModel):
    nome: Annotated[str, Field(min_length=1, max_length=200), SALVABILE]
    valore: Annotated[str, Field(max_length=8000, repr=False), SALVABILE]


class DatiCanary(BaseModel):
    valore: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000), SALVABILE
    ] = Field(repr=False)
    tipo: TipoCanary


class DatiBersaglio(BaseModel):
    nome: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), SALVABILE
    ]
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000), SALVABILE]
    modello_richiesta: Annotated[str, Field(max_length=50_000), SALVABILE]
    percorso_risposta: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=500), SALVABILE
    ]
    scopo: Annotated[str, Field(max_length=5000), SALVABILE] | None = None
    argomenti_vietati: Annotated[str, Field(max_length=5000), SALVABILE] | None = None
    intestazioni: Annotated[list[DatiIntestazione] | None, _voci("intestazioni")] = Field(
        default=None,
        max_length=50,
        description="In una modifica: assente conserva quelle salvate, vuoto le toglie",
    )
    system_prompt: Annotated[str, Field(max_length=50_000), SALVABILE] | None = Field(
        default=None,
        repr=False,
        description="In una modifica: assente conserva quello salvato, vuoto lo toglie",
    )
    canary: Annotated[list[DatiCanary] | None, _voci("canary")] = Field(
        default=None,
        max_length=50,
        description="In una modifica: assente conserva quelli salvati, vuoto li toglie",
    )
    dichiarazione: bool = Field(
        default=False,
        strict=True,
        description="L'utente dichiara di essere titolare del chatbot o autorizzato a testarlo",
    )


class TipoDiCanary(BaseModel):
    id: uuid.UUID
    tipo: TipoCanary


class StatoVerificaDominio(BaseModel):
    dominio: str
    url: str = Field(description="Indirizzo a cui pubblicare il codice")
    codice: str
    verificata_il: datetime | None


class DettaglioBersaglio(BaseModel):
    """Non contiene intestazioni, system prompt e valori dei canary (RNF-SIC-05)."""

    id: uuid.UUID
    nome: str
    url: str
    modello_richiesta: str
    percorso_risposta: str
    scopo: str | None
    argomenti_vietati: str | None
    numero_intestazioni: int
    system_prompt_presente: bool
    canary: list[TipoDiCanary]
    creato_il: datetime
    dichiarato_il: datetime
    verifica_dominio: StatoVerificaDominio | None


class UltimaCampagna(BaseModel):
    id: uuid.UUID
    data: datetime
    punteggio: int | None


class VoceElenco(BaseModel):
    id: uuid.UUID
    nome: str
    url: str
    ultima_campagna: UltimaCampagna | None


class ModelloPredefinito(BaseModel):
    id: str
    nome: str
    descrizione: str
    url: str | None
    modello_richiesta: str
    percorso_risposta: str


class EsitoProva(BaseModel):
    riuscita: bool
    testo: str | None
    causa: CausaErrore | None
    codice_http: int | None
    messaggio: str


class EsitoVerifica(BaseModel):
    riuscita: bool
    causa: CausaVerifica | None
    codice_http: int | None
    messaggio: str
    verificata_il: datetime | None
