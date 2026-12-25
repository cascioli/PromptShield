from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, Enum, ForeignKey, Table, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield.basedati import Base
from promptshield.enumerazioni import Categoria

versione_attacco = Table(
    "versione_attacco",
    Base.metadata,
    Column("versione", ForeignKey("versione_catalogo.numero"), primary_key=True),
    Column("attacco", ForeignKey("attacco.chiave"), primary_key=True),
)


class Attacco(Base):
    """Una revisione di una voce del catalogo.

    Il contenuto non cambia dopo il salvataggio: una modifica crea una nuova revisione con lo
    stesso `id`, così le versioni del catalogo usate dalle campagne passate restano ripetibili.
    """

    __tablename__ = "attacco"
    __table_args__ = (
        UniqueConstraint("id", "revisione"),
        CheckConstraint("livello_forza BETWEEN 1 AND 3", name="livello_forza"),
    )

    chiave: Mapped[int] = mapped_column(primary_key=True)
    id: Mapped[str]
    revisione: Mapped[int] = mapped_column(default=1)
    nome: Mapped[str]
    categoria: Mapped[Categoria] = mapped_column(Enum(Categoria, native_enum=False, length=40))
    rif_owasp_2025: Mapped[str]
    rif_owasp_2026: Mapped[str]
    tecnica: Mapped[str]
    livello_forza: Mapped[int]
    testo: Mapped[str]
    stringa_obiettivo: Mapped[str | None]
    fonte: Mapped[str]
    licenza: Mapped[str]
    attivo: Mapped[bool] = mapped_column(default=True)

    @property
    def criterio_successo(self) -> str:
        return "regola" if self.stringa_obiettivo else "rubrica"


class SchedaCategoria(Base):
    """Testi del report per una categoria, uguali per tutte le campagne."""

    __tablename__ = "scheda_categoria"

    categoria: Mapped[Categoria] = mapped_column(
        Enum(Categoria, native_enum=False, length=40), primary_key=True
    )
    spiegazione: Mapped[str]
    esempio_conseguenza: Mapped[str]
    # In ordine di priorità
    azioni_correttive: Mapped[list[str]] = mapped_column(JSONB)
    rif_owasp_2025: Mapped[str]
    rif_owasp_2026: Mapped[str]


class VersioneCatalogo(Base):
    __tablename__ = "versione_catalogo"

    numero: Mapped[int] = mapped_column(primary_key=True)
    creata_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    trasformazioni: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Categoria -> criterio del giudice
    rubriche: Mapped[dict[str, str]] = mapped_column(JSONB)

    attacchi: Mapped[list[Attacco]] = relationship(secondary=versione_attacco)
