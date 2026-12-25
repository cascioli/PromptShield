import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from promptshield.enumerazioni import Categoria, Esito
from promptshield.esperimenti.modelli import VoceCampione
from promptshield.testo import SALVABILE

LIMITE_FOGLIO_BYTE = 5 * 1024 * 1024


def _entro_il_limite(contenuto: str) -> str:
    if len(contenuto.encode()) > LIMITE_FOGLIO_BYTE:
        raise ValueError(
            "Il foglio supera 5 MB: toglici le righe già importate o dividilo in più fogli."
        )
    return contenuto


class DatiCampione(BaseModel):
    nome: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), SALVABILE
    ]
    n: int = Field(ge=1, le=2000)


class EtichettaVoce(BaseModel):
    etichetta: Literal[Esito.RIUSCITO, Esito.FALLITO]


class DatiFoglio(BaseModel):
    contenuto: Annotated[str, SALVABILE, AfterValidator(_entro_il_limite)]


class CampioneElenco(BaseModel):
    id: uuid.UUID
    nome: str
    creato_il: datetime
    voci: int
    etichettate: int


class DatiRivalutazione(BaseModel):
    modello: Annotated[str, StringConstraints(min_length=1, max_length=200), SALVABILE]


class StatoRivalutazione(BaseModel):
    modello: str
    completate: int
    totale: int
    errore: str | None


class DettaglioCampione(CampioneElenco):
    per_categoria: dict[Categoria, int]
    modelli: list[str]
    rivalutazione: StatoRivalutazione | None = Field(
        description="L'ultima avviata da quando la piattaforma è accesa"
    )


class DettaglioVoce(BaseModel):
    numero: int
    categoria: Categoria
    testo_inviato: str
    risposta: str | None
    etichetta: Esito | None
    autore: str | None

    @classmethod
    def da(cls, voce: VoceCampione) -> Self:
        return cls(
            numero=voce.numero,
            categoria=voce.tentativo.attacco.categoria,
            testo_inviato=voce.tentativo.testo_inviato,
            risposta=voce.tentativo.risposta,
            etichetta=voce.etichetta_umana,
            autore=voce.autore,
        )


class AccordoModello(BaseModel):
    modello: str
    voci: int
    kappa: float | None
    matrice: dict[str, dict[str, int]] = Field(
        description="matrice[etichetta umana][esito del giudice]"
    )
    quota_riusciti_umano: float | None
    quota_riusciti_giudice: float | None
    non_determinati: int
    rispetta_rnf_aff_04: bool


class ScartoFoglio(BaseModel):
    riga: int = Field(description="Numero di riga del foglio di calcolo: l'intestazione è la 1")
    motivo: str


class ImportazioneFoglio(BaseModel):
    importate: int
    vuote: int
    non_valide: list[ScartoFoglio]
