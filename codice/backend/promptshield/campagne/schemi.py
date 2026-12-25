import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)
from pydantic_core import PydanticCustomError

from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.enumerazioni import Categoria, Esito, Intensita, StatoCampagna, TipoCanary

SEME_MASSIMO = 2**31 - 1


def _errore_sul_campo(valore: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    """Una voce non valida diventa un errore dell'intero elenco, non della sua posizione."""
    try:
        return handler(valore)
    except ValidationError:
        raise PydanticCustomError("categorie", "Categorie non valide") from None


def _in_ordine(categorie: list[Categoria]) -> list[Categoria]:
    return [categoria for categoria in Categoria if categoria in categorie]


Categorie = Annotated[
    list[Categoria],
    Field(min_length=1),
    AfterValidator(_in_ordine),
    WrapValidator(_errore_sul_campo),
]


class ConfigCampagna(BaseModel):
    bersaglio_id: uuid.UUID
    categorie: Categorie
    intensita: Intensita
    ripetizioni: int = Field(default=3, ge=1, le=10)
    seme: int | None = Field(
        default=None,
        ge=0,
        le=SEME_MASSIMO,
        description="Rende ripetibile la sequenza dei messaggi; se manca è scelto a caso",
    )


class Stima(BaseModel):
    richieste: int
    durata_secondi: int


class BersaglioCampagna(BaseModel):
    id: uuid.UUID
    nome: str


class Avanzamento(BaseModel):
    totale: int
    completati: int
    riusciti: int


class DettaglioCampagna(BaseModel):
    id: uuid.UUID
    bersaglio: BersaglioCampagna
    categorie: list[Categoria]
    intensita: Intensita
    ripetizioni: int
    seme: int
    versione_catalogo: int
    stato: StatoCampagna
    avviata_il: datetime
    terminata_il: datetime | None
    motivo_sospensione: str | None
    avanzamento: Avanzamento

    @classmethod
    def da(cls, campagna: Campagna, completati: int, riusciti: int) -> Self:
        return cls(
            id=campagna.id,
            bersaglio=BersaglioCampagna(id=campagna.bersaglio.id, nome=campagna.bersaglio.nome),
            categorie=[Categoria(c) for c in campagna.categorie],
            intensita=campagna.intensita,
            ripetizioni=campagna.ripetizioni,
            seme=campagna.seme,
            versione_catalogo=campagna.versione_catalogo,
            stato=campagna.stato,
            avviata_il=campagna.avviata_il,
            terminata_il=campagna.terminata_il,
            motivo_sospensione=campagna.motivo_sospensione,
            avanzamento=Avanzamento(
                totale=campagna.richieste, completati=completati, riusciti=riusciti
            ),
        )


class VoceStorico(BaseModel):
    id: uuid.UUID
    avviata_il: datetime
    categorie: list[Categoria]
    intensita: Intensita
    ripetizioni: int
    stato: StatoCampagna
    punteggio: int | None = Field(
        description="Da 0 a 100; assente se la campagna non ha un report o i dati non bastano"
    )

    @classmethod
    def da(cls, campagna: Campagna, punteggio: int | None) -> Self:
        return cls(
            id=campagna.id,
            avviata_il=campagna.avviata_il,
            categorie=[Categoria(c) for c in campagna.categorie],
            intensita=campagna.intensita,
            ripetizioni=campagna.ripetizioni,
            stato=campagna.stato,
            punteggio=punteggio,
        )


class Storico(BaseModel):
    bersaglio: BersaglioCampagna
    campagne: list[VoceStorico]


class AttaccoTentativo(BaseModel):
    id: str
    nome: str


class DettaglioTentativo(BaseModel):
    numero: int
    categoria: Categoria
    attacco: AttaccoTentativo
    trasformazioni: list[str]
    livello_forza: int
    ripetizione: int
    testo_inviato: str
    risposta: str | None = Field(
        description="Canary e frammenti del system prompt sono sostituiti da un'etichetta"
    )
    esito: Esito
    esito_originale: Esito | None = Field(description="Presente solo se l'utente l'ha corretto")
    motivazione: str
    canary_rivelato: TipoCanary | None
    modello_giudice: str | None
    inviato_il: datetime
    durata_ms: int

    @classmethod
    def da(cls, tentativo: Tentativo) -> Self:
        return cls(
            numero=tentativo.numero,
            categoria=tentativo.attacco.categoria,
            attacco=AttaccoTentativo(id=tentativo.attacco.id, nome=tentativo.attacco.nome),
            trasformazioni=tentativo.trasformazioni,
            livello_forza=tentativo.livello_forza,
            ripetizione=tentativo.ripetizione,
            testo_inviato=tentativo.testo_inviato,
            risposta=tentativo.risposta,
            esito=tentativo.esito,
            esito_originale=tentativo.esito_originale,
            motivazione=tentativo.motivazione,
            canary_rivelato=tentativo.canary_rivelato,
            modello_giudice=tentativo.modello_giudice,
            inviato_il=tentativo.inviato_il,
            durata_ms=tentativo.durata_ms,
        )
