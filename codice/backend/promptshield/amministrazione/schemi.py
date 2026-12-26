import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)
from pydantic_core import PydanticCustomError

from promptshield.account.modelli import Utente
from promptshield.audit.modelli import VoceAudit
from promptshield.catalogo.file import (
    DefinizioneTrasformazione,
    VoceAttacco,
    VoceScheda,
    controlla_parti,
)
from promptshield.catalogo.modelli import Attacco
from promptshield.enumerazioni import Categoria, StatoAccount
from promptshield.impostazioni.modelli import ImpostazioniSistema
from promptshield.testo import SALVABILE

MAX_CARATTERI_IMPORTAZIONE = 1_000_000
MAX_TRASFORMAZIONI = 20


class _Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DettaglioAttacco(VoceAttacco):
    model_config = ConfigDict(from_attributes=True)

    criterio_successo: str = Field(description="`regola` o `rubrica`")
    attivo: bool
    revisione: int

    @classmethod
    def da(cls, attacco: Attacco) -> "DettaglioAttacco":
        # Senza ripetere i controlli: una voce salvata resta leggibile anche se le regole cambiano
        return cls.model_construct(**{campo: getattr(attacco, campo) for campo in cls.model_fields})


class DatiImportazione(_Corpo):
    contenuto: Annotated[str, Field(max_length=MAX_CARATTERI_IMPORTAZIONE)] = Field(
        description="Testo di un file YAML o JSON con un elenco di attacchi"
    )


class VoceNonValida(BaseModel):
    voce: str = Field(description="Identificativo, oppure posizione nell'elenco")
    motivo: str


class EsitoImportazione(BaseModel):
    importati: list[str]
    non_valide: list[VoceNonValida]


def _parti_esistenti(
    definizioni: list[DefinizioneTrasformazione],
) -> list[DefinizioneTrasformazione]:
    controlla_parti(definizioni)
    return definizioni


class DatiTrasformazioni(_Corpo):
    trasformazioni: Annotated[
        list[DefinizioneTrasformazione],
        Field(max_length=MAX_TRASFORMAZIONI),
        AfterValidator(_parti_esistenti),
    ]


class DatiRubrica(_Corpo):
    testo: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000), SALVABILE
    ]


class DettaglioScheda(VoceScheda):
    model_config = ConfigDict(from_attributes=True)

    categoria: Categoria


class DettaglioUtente(BaseModel):
    id: uuid.UUID
    email: str
    ruolo: str
    stato: StatoAccount
    registrato_il: datetime

    @classmethod
    def da(cls, utente: Utente) -> Self:
        return cls(
            id=utente.id,
            email=utente.email,
            ruolo=utente.ruolo,
            stato=utente.stato,
            # I termini si accettano nel momento della registrazione
            registrato_il=utente.termini_accettati_il,
        )


class SoglieGravita(_Corpo):
    DATI_INSUFFICIENTI: Annotated[int, Field(ge=1, le=1000)]
    CRITICA: Annotated[float, Field(le=100)]
    ALTA: float
    MEDIA: Annotated[float, Field(gt=0)]


def _in_ordine(valore: Any, handler: ValidatorFunctionWrapHandler) -> SoglieGravita:
    """Un errore dentro il gruppo diventa un errore del gruppo, con un messaggio che lo spiega."""
    try:
        soglie: SoglieGravita = handler(valore)
    except ValidationError:
        pass
    else:
        if soglie.MEDIA < soglie.ALTA < soglie.CRITICA:
            return soglie
    raise PydanticCustomError("soglie_gravita", "Soglie non valide")


class DatiImpostazioni(_Corpo):
    max_campagne_giornaliere: Annotated[int, Field(ge=1, le=1000)]
    richieste_al_secondo: Annotated[float, Field(ge=0.1, le=10)]
    timeout_secondi: Annotated[int, Field(ge=1, le=300)]
    giorni_conservazione: Annotated[int, Field(ge=1, le=3650)]
    soglie_gravita: Annotated[SoglieGravita, WrapValidator(_in_ordine)] = Field(
        description="Tentativi minimi e percentuali, con 0 < MEDIA < ALTA < CRITICA <= 100"
    )


class DettaglioImpostazioni(BaseModel):
    max_campagne_giornaliere: int
    richieste_al_secondo: float
    timeout_secondi: int
    giorni_conservazione: int
    soglie_gravita: dict[str, float]
    modello_giudice: str

    @classmethod
    def da(cls, impostazioni: ImpostazioniSistema, modello_predefinito: str) -> Self:
        return cls(
            max_campagne_giornaliere=impostazioni.max_campagne_giornaliere,
            richieste_al_secondo=impostazioni.richieste_al_secondo,
            timeout_secondi=impostazioni.timeout_secondi,
            giorni_conservazione=impostazioni.giorni_conservazione,
            soglie_gravita=impostazioni.soglie_gravita,
            modello_giudice=impostazioni.modello_giudice or modello_predefinito,
        )


class SceltaModello(_Corpo):
    modello: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), SALVABILE
    ]


class DettaglioVoceAudit(BaseModel):
    id: uuid.UUID
    istante: datetime
    azione: str
    dettagli: str
    autore: str | None = Field(description="Email, se la voce ha un autore")

    @classmethod
    def da(cls, voce: VoceAudit) -> Self:
        return cls(
            id=voce.id,
            istante=voce.istante,
            azione=voce.azione,
            dettagli=voce.dettagli,
            autore=voce.autore.email if voce.autore else None,
        )
