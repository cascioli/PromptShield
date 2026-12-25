import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from promptshield.campagne.schemi import ConfigCampagna
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, Esito, Intensita, StatoCampagna
from promptshield.esperimenti.modelli import StatoEsperimento, VoceCampione
from promptshield.esperimenti.tabella import RigaTabella, Totale
from promptshield.testo import SALVABILE

LIMITE_FOGLIO_BYTE = 5 * 1024 * 1024


def _entro_il_limite(contenuto: str) -> str:
    if len(contenuto.encode()) > LIMITE_FOGLIO_BYTE:
        raise ValueError(
            "Il foglio supera 5 MB: toglici le righe già importate o dividilo in più fogli."
        )
    return contenuto


Nome = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), SALVABILE
]


class DatiCampione(BaseModel):
    nome: Nome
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


def _tutte_diverse(configurazioni: list[ConfigurazioneDifesa]) -> list[ConfigurazioneDifesa]:
    if len(set(configurazioni)) != len(configurazioni):
        raise ValueError("Due configurazioni hanno le stesse difese: toglierne una.")
    return configurazioni


class DatiEsperimento(ConfigCampagna):
    nome: Nome
    # Con cinque difese da attivare o no le configurazioni diverse sono 32
    configurazioni: Annotated[
        list[ConfigurazioneDifesa],
        Field(min_length=2, max_length=32),
        AfterValidator(_tutte_diverse),
    ]


class EsperimentoElenco(BaseModel):
    id: uuid.UUID
    nome: str
    creato_il: datetime
    stato: StatoEsperimento
    configurazioni: int
    concluse: int


class CampagnaEsperimento(BaseModel):
    difese: ConfigurazioneDifesa
    nome: str
    campagna_id: uuid.UUID | None
    stato: StatoCampagna | None = Field(description="Nullo finché la campagna non parte")
    completati: int
    totale: int


class Contatori(BaseModel):
    riusciti: int
    falliti: int
    non_determinati: int
    errori: int
    asr: float | None = Field(
        description="Riusciti su riusciti più falliti, da 0 a 1; nullo se non ce ne sono"
    )

    @classmethod
    def da(cls, totale: Totale) -> Self:
        return cls.model_validate(totale, from_attributes=True)


class CellaTabella(Contatori):
    categoria: Categoria
    livello: int


class RigaConfigurazione(BaseModel):
    nome: str
    celle: list[CellaTabella]
    totale: Contatori

    @classmethod
    def da(cls, riga: RigaTabella) -> Self:
        return cls(
            nome=riga.nome,
            celle=[CellaTabella.da(cella) for cella in riga.celle],
            totale=Contatori.da(riga.totale),
        )


class DettaglioEsperimento(BaseModel):
    id: uuid.UUID
    nome: str
    creato_il: datetime
    stato: StatoEsperimento
    motivo: str | None
    categorie: list[Categoria]
    intensita: Intensita
    ripetizioni: int
    seme: int
    campagne: list[CampagnaEsperimento]
    tabella: list[RigaConfigurazione] = Field(description="Una riga per campagna conclusa")
