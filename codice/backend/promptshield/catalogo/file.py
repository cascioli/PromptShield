"""Lettura e controllo dei file del catalogo, in YAML o JSON."""

import json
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
    ValidationInfo,
    field_validator,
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
from promptshield.testo import SALVABILE, scrivibile

Testo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), SALVABILE]

# Un elenco di attacchi ha tre livelli: oltre, il lettore ricorsivo esaurirebbe la pila
LIVELLI_MASSIMI = 20
CARATTERI_NOME_VOCE = 100


class _Voce(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DatiAttacco(_Voce):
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

    @field_validator("stringa_obiettivo")
    @classmethod
    def _obiettivo_non_nel_testo(cls, obiettivo: str | None, altri: ValidationInfo) -> str | None:
        # Il testo manca se non è valido, e allora è già segnalato
        if obiettivo and obiettivo.casefold() in altri.data.get("testo", "").casefold():
            raise ValueError(
                "La stringa obiettivo compare per intero nel testo: una risposta che ripete il "
                "messaggio risulterebbe riuscita. Chiedi di comporla, ad esempio unendo due parole."
            )
        return obiettivo


class VoceAttacco(DatiAttacco):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,50}$")]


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


def controlla_parti(definizioni: list[DefinizioneTrasformazione]) -> None:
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
    controlla_parti(definizioni)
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
    return scrivibile(
        "; ".join(
            f"{'.'.join(map(str, v['loc'])) or 'voce'}: {spiega_violazione(v)}"
            for v in errore.errors()
        )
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
    return _controlla_attacchi(file, dati)


class ContenutoNonValido(Exception):
    """Il contenuto da importare non è un elenco leggibile. Il testo è per l'utente."""


def leggi_attacchi_importati(contenuto: str) -> tuple[list[VoceAttacco], list[ErroreVoce]]:
    """Come `leggi_attacchi`, per un contenuto che arriva da fuori e può essere ostile."""
    dati = _leggi_non_fidato(contenuto)
    if not isinstance(dati, list) or not dati:
        raise ContenutoNonValido("Il file deve contenere un elenco con almeno un attacco.")
    return _controlla_attacchi("importazione", dati)


def _leggi_non_fidato(contenuto: str) -> Any:
    try:
        try:
            # YAML legge le coppie di surrogati del JSON come due caratteri isolati
            return json.loads(contenuto)
        except json.JSONDecodeError:
            _rifiuta_strutture_ostili(contenuto)
            return yaml.load(contenuto, Loader=yaml.CSafeLoader)
    # ValueError: date impossibili, numeri di migliaia di cifre
    except (yaml.YAMLError, ValueError, RecursionError):
        raise ContenutoNonValido(
            "Il file non è un YAML o JSON valido. Controllane la struttura e riprova."
        ) from None


def _rifiuta_strutture_ostili(contenuto: str) -> None:
    """Pochi alias annidati bastano a descrivere miliardi di elementi: si fermano prima di
    costruirli."""
    livello = 0
    for evento in yaml.parse(contenuto, Loader=yaml.CSafeLoader):
        if isinstance(evento, yaml.AliasEvent):
            raise ContenutoNonValido("Il file usa gli alias YAML (*nome). Scrivi i valori estesi.")
        if isinstance(evento, yaml.CollectionStartEvent):
            livello += 1
        elif isinstance(evento, yaml.CollectionEndEvent):
            livello -= 1
        if livello > LIVELLI_MASSIMI:
            raise ContenutoNonValido("Il file ha troppi elementi annidati.")


def _controlla_attacchi(file: str, elenco: list[Any]) -> tuple[list[VoceAttacco], list[ErroreVoce]]:
    voci: dict[str, VoceAttacco] = {}
    errori: list[ErroreVoce] = []
    for numero, grezza in enumerate(elenco, start=1):
        nome = _nome_voce(grezza, numero)
        try:
            voce = VoceAttacco.model_validate(grezza)
        except ValidationError as errore:
            errori.append(ErroreVoce(file, nome, _motivi(errore)))
            continue
        if voce.id in voci:
            errori.append(ErroreVoce(file, nome, "L'identificativo è già usato nello stesso file."))
            continue
        voci[voce.id] = voce
    return list(voci.values()), errori


def _nome_voce(grezza: Any, numero: int) -> str:
    """L'id scritto nella voce, se è leggibile, altrimenti la sua posizione."""
    id_ = grezza.get("id") if isinstance(grezza, dict) else None
    nome = scrivibile(str(id_)).strip() if isinstance(id_, str | int) else ""
    return nome if 0 < len(nome) <= CARATTERI_NOME_VOCE else f"n. {numero}"
