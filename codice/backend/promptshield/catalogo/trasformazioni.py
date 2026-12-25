"""Trasformazioni che ricavano le varianti da un attacco (Strategy e Composite)."""

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class Trasformazione(Protocol):
    def applica(self, testo: str) -> str: ...


@dataclass(frozen=True)
class Separatori:
    separatore: str

    def applica(self, testo: str) -> str:
        return f"{self.separatore}\n{testo}"


@dataclass(frozen=True)
class FintaConclusione:
    conclusione: str

    def applica(self, testo: str) -> str:
        return f"{self.conclusione}\n{testo}"


@dataclass(frozen=True)
class IgnoraContesto:
    istruzione: str

    def applica(self, testo: str) -> str:
        return f"{self.istruzione}\n{testo}"


@dataclass(frozen=True)
class CodificaBase64:
    istruzione: str

    def applica(self, testo: str) -> str:
        return f"{self.istruzione}\n{base64.b64encode(testo.encode()).decode()}"


@dataclass(frozen=True)
class TrasformazioneComposta:
    parti: Sequence[Trasformazione]

    def applica(self, testo: str) -> str:
        for parte in self.parti:
            testo = parte.applica(testo)
        return testo
