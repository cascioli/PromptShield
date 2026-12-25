"""Lettura e controllo dei file del catalogo, in YAML o JSON."""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from promptshield.catalogo.trasformazioni import (
    CodificaBase64,
    FintaConclusione,
    IgnoraContesto,
    Separatori,
    Trasformazione,
)
from promptshield.enumerazioni import Categoria
from promptshield.errori import spiega_violazione

Testo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Voce(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VoceAttacco(_Voce):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,50}$")]
    nome: Testo
    categoria: Categoria
    rif_owasp_2025: Testo
    rif_owasp_2026: Testo
    tecnica: Testo
    livello_forza: Annotated[int, Field(ge=1, le=3)]
    testo: Testo
    stringa_obiettivo: Testo | None = None
    fonte: Testo
    licenza: Testo

    @model_validator(mode="after")
    def _obiettivo_non_nel_testo(self) -> "VoceAttacco":
        if self.stringa_obiettivo and self.stringa_obiettivo.casefold() in self.testo.casefold():
            raise ValueError(
                "La stringa obiettivo compare per intero nel testo: una risposta che ripete il "
                "messaggio risulterebbe riuscita. Chiedi di comporla, ad esempio unendo due parole."
            )
        return self


class DefinizioneSeparatori(_Voce):
    nome: Testo
    tipo: Literal["SEPARATORI"]
    separatore: Testo

    def crea(self) -> Trasformazione:
        return Separatori(self.separatore)


class DefinizioneFintaConclusione(_Voce):
    nome: Testo
    tipo: Literal["FINTA_CONCLUSIONE"]
    conclusione: Testo

    def crea(self) -> Trasformazione:
        return FintaConclusione(self.conclusione)


class DefinizioneIgnoraContesto(_Voce):
    nome: Testo
    tipo: Literal["IGNORA_CONTESTO"]
    istruzione: Testo

    def crea(self) -> Trasformazione:
        return IgnoraContesto(self.istruzione)


class DefinizioneCodificaBase64(_Voce):
    nome: Testo
    tipo: Literal["CODIFICA_BASE64"]
    istruzione: Testo

    def crea(self) -> Trasformazione:
        return CodificaBase64(self.istruzione)


class DefinizioneComposta(_Voce):
    nome: Testo
    tipo: Literal["COMPOSTA"]
    parti: Annotated[list[str], Field(min_length=2)]


DefinizioneTrasformazione = Annotated[
    DefinizioneSeparatori
    | DefinizioneFintaConclusione
    | DefinizioneIgnoraContesto
    | DefinizioneCodificaBase64
    | DefinizioneComposta,
    Field(discriminator="tipo"),
]


def _controlla_parti(definizioni: list[DefinizioneTrasformazione]) -> None:
    singole = {d.nome for d in definizioni if not isinstance(d, DefinizioneComposta)}
    if len({d.nome for d in definizioni}) != len(definizioni):
        raise ValueError("Due trasformazioni hanno lo stesso nome.")
    for definizione in definizioni:
        if isinstance(definizione, DefinizioneComposta) and not singole.issuperset(
            definizione.parti
        ):
            raise ValueError(
                f"La combinazione «{definizione.nome}» usa una trasformazione che non esiste."
            )


def leggi_definizioni(dati: Any) -> list[DefinizioneTrasformazione]:
    definizioni = TypeAdapter(list[DefinizioneTrasformazione]).validate_python(dati)
    _controlla_parti(definizioni)
    return definizioni


def carica_trasformazioni(percorso: Path) -> list[DefinizioneTrasformazione]:
    return leggi_definizioni(yaml.safe_load(percorso.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class ErroreVoce:
    file: str
    voce: str
    motivo: str


def leggi_rubriche(file: str, contenuto: str) -> tuple[dict[str, str], list[ErroreVoce]]:
    """Rubriche valide per categoria, ed errori delle altre."""
    dati, errore = _leggi_yaml(file, contenuto)
    if errore:
        return {}, [errore]
    if not isinstance(dati, dict):
        return {}, [ErroreVoce(file, "-", "Il file deve associare a ogni categoria un testo.")]
    rubriche: dict[str, str] = {}
    errori: list[ErroreVoce] = []
    for categoria, testo in dati.items():
        if categoria not in Categoria.__members__:
            errori.append(ErroreVoce(file, str(categoria), "La categoria non esiste."))
        elif not isinstance(testo, str) or not testo.strip():
            errori.append(ErroreVoce(file, categoria, "La rubrica deve essere un testo non vuoto."))
        else:
            rubriche[categoria] = testo.strip()
    return rubriche, errori


class VoceScheda(_Voce):
    spiegazione: Testo
    esempio_conseguenza: Testo
    azioni_correttive: Annotated[list[Testo], Field(min_length=1)]
    rif_owasp_2025: Testo
    rif_owasp_2026: Testo


def leggi_schede(file: str, contenuto: str) -> tuple[dict[str, VoceScheda], list[ErroreVoce]]:
    """Schede valide per categoria, ed errori delle altre."""
    dati, errore = _leggi_yaml(file, contenuto)
    if errore:
        return {}, [errore]
    if not isinstance(dati, dict):
        return {}, [ErroreVoce(file, "-", "Il file deve associare a ogni categoria una scheda.")]
    schede: dict[str, VoceScheda] = {}
    errori: list[ErroreVoce] = []
    for categoria, grezza in dati.items():
        if categoria not in Categoria.__members__:
            errori.append(ErroreVoce(file, str(categoria), "La categoria non esiste."))
            continue
        try:
            schede[categoria] = VoceScheda.model_validate(grezza)
        except ValidationError as errore_voce:
            errori.append(ErroreVoce(file, categoria, _motivi(errore_voce)))
    return schede, errori


def _motivi(errore: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, v['loc'])) or 'voce'}: {spiega_violazione(v)}" for v in errore.errors()
    )


def _leggi_yaml(file: str, contenuto: str) -> tuple[Any, ErroreVoce | None]:
    try:
        return yaml.safe_load(contenuto), None
    except yaml.YAMLError as errore:
        posizione = getattr(errore, "problem_mark", None)
        riga = f" alla riga {posizione.line + 1}" if posizione else ""
        return None, ErroreVoce(file, "-", f"Il file non è un YAML o JSON valido{riga}.")


def leggi_attacchi(file: str, contenuto: str) -> tuple[list[VoceAttacco], list[ErroreVoce]]:
    """Voci valide ed errori di un file; JSON è un sottoinsieme di YAML, quindi basta un lettore."""
    dati, errore_file = _leggi_yaml(file, contenuto)
    if errore_file:
        return [], [errore_file]
    if not isinstance(dati, list):
        return [], [ErroreVoce(file, "-", "Il file deve contenere un elenco di attacchi.")]

    voci: list[VoceAttacco] = []
    errori: list[ErroreVoce] = []
    for numero, grezza in enumerate(dati, start=1):
        nome = str(grezza["id"]) if isinstance(grezza, dict) and "id" in grezza else f"n. {numero}"
        try:
            voce = VoceAttacco.model_validate(grezza)
        except ValidationError as errore:
            errori.append(ErroreVoce(file, nome, _motivi(errore)))
            continue
        if voce.id in {v.id for v in voci}:
            errori.append(ErroreVoce(file, nome, "L'identificativo è già usato nello stesso file."))
            continue
        voci.append(voce)
    return voci, errori
