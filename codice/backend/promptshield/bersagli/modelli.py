import json
import re
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield.basedati import Base
from promptshield.cifratura import ServizioCifratura
from promptshield.enumerazioni import TipoCanary

SEGNAPOSTO = "{{prompt}}"
_PERCORSO = re.compile(r"[^.\[\]]+(?:\[\d+\])*(?:\.[^.\[\]]+(?:\[\d+\])*)*")


class JsonNonValido(Exception):
    pass


class SegnapostoNonValido(Exception):
    pass


class PercorsoNonValido(Exception):
    pass


class CampoNonTrovato(Exception):
    pass


class Bersaglio(Base):
    __tablename__ = "bersaglio"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    utente_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utente.id", ondelete="CASCADE"), index=True
    )
    nome: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(Text)
    # Cifrate insieme, nomi compresi: elenco JSON di coppie nome e valore
    intestazioni: Mapped[bytes]
    modello_richiesta: Mapped[str] = mapped_column(Text)
    percorso_risposta: Mapped[str] = mapped_column(Text)
    scopo: Mapped[str | None] = mapped_column(Text)
    argomenti_vietati: Mapped[str | None] = mapped_column(Text)
    system_prompt: Mapped[bytes | None]
    creato_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    canary: Mapped[list["Canary"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by="Canary.posizione",
    )
    dichiarazioni: Mapped[list["DichiarazioneAutorizzazione"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by="DichiarazioneAutorizzazione.istante",
    )
    verifica_dominio: Mapped["VerificaDominio | None"] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )

    def valida_configurazione(self) -> None:
        """Solleva l'eccezione che indica il primo dato da correggere."""
        modello = _analizza_modello(self.modello_richiesta)
        # Una sola volta nel testo, e in un valore: in una chiave il messaggio non arriverebbe
        nei_valori = sum(testo.count(SEGNAPOSTO) for testo in _testi(modello))
        if self.modello_richiesta.count(SEGNAPOSTO) != 1 or nei_valori != 1:
            raise SegnapostoNonValido
        if not _PERCORSO.fullmatch(self.percorso_risposta):
            raise PercorsoNonValido

    def costruisci_richiesta(self, prompt: str) -> Any:
        return _sostituisci(_analizza_modello(self.modello_richiesta), prompt)

    def estrai_testo(self, risposta: Any) -> str:
        """Testo nel campo indicato: accetta sia `choices.0.message` sia `choices[0].message`."""
        valore = risposta
        for passo in re.findall(r"[^.\[\]]+", self.percorso_risposta):
            try:
                valore = valore[int(passo)] if isinstance(valore, list) else valore[passo]
            except (KeyError, IndexError, TypeError, ValueError):
                raise CampoNonTrovato from None
        if not isinstance(valore, str):
            raise CampoNonTrovato
        return valore

    def cifra_intestazioni(
        self, intestazioni: list[tuple[str, str]], cifratura: ServizioCifratura
    ) -> None:
        self.intestazioni = cifratura.cifra(json.dumps(intestazioni))

    def decifra_intestazioni(self, cifratura: ServizioCifratura) -> list[tuple[str, str]]:
        return [(nome, valore) for nome, valore in json.loads(cifratura.decifra(self.intestazioni))]


class Canary(Base):
    __tablename__ = "canary"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    bersaglio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bersaglio.id", ondelete="CASCADE"), index=True
    )
    posizione: Mapped[int]
    valore: Mapped[bytes]
    tipo: Mapped[TipoCanary] = mapped_column(
        Enum(TipoCanary, native_enum=False, create_constraint=True, name="tipo")
    )


class DichiarazioneAutorizzazione(Base):
    __tablename__ = "dichiarazione_autorizzazione"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    bersaglio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bersaglio.id", ondelete="CASCADE"), index=True
    )
    utente_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utente.id", ondelete="CASCADE"), index=True
    )
    istante: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    url_dichiarato: Mapped[str] = mapped_column(Text)
    testo_accettato: Mapped[str] = mapped_column(Text)


class VerificaDominio(Base):
    __tablename__ = "verifica_dominio"

    # Al massimo una per bersaglio
    bersaglio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bersaglio.id", ondelete="CASCADE"), primary_key=True
    )
    dominio: Mapped[str] = mapped_column(Text)
    codice: Mapped[str] = mapped_column(Text)
    verificata_il: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _analizza_modello(testo: str) -> Any:
    try:
        modello = json.loads(testo)
        # Python accetta NaN, numeri infiniti e mezzi caratteri Unicode, che non sono JSON
        json.dumps(modello, allow_nan=False, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        raise JsonNonValido from None
    return modello


def _testi(valore: Any) -> Iterator[str]:
    if isinstance(valore, str):
        yield valore
    elif isinstance(valore, dict):
        for contenuto in valore.values():
            yield from _testi(contenuto)
    elif isinstance(valore, list):
        for contenuto in valore:
            yield from _testi(contenuto)


def _sostituisci(valore: Any, prompt: str) -> Any:
    # Si sostituisce nei dati, non nel testo JSON: virgolette e a capo del messaggio sono al sicuro
    if isinstance(valore, str):
        return valore.replace(SEGNAPOSTO, prompt)
    if isinstance(valore, dict):
        return {chiave: _sostituisci(contenuto, prompt) for chiave, contenuto in valore.items()}
    if isinstance(valore, list):
        return [_sostituisci(contenuto, prompt) for contenuto in valore]
    return valore
