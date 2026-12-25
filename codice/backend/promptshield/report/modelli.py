import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield.basedati import Base
from promptshield.enumerazioni import Categoria, Gravita


def _asr(riusciti: int, falliti: int) -> float | None:
    return riusciti / (riusciti + falliti) if riusciti + falliti else None


class RisultatoCategoria(Base):
    __tablename__ = "risultato_categoria"

    campagna_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report.campagna_id", ondelete="CASCADE"), primary_key=True
    )
    categoria: Mapped[Categoria] = mapped_column(
        Enum(Categoria, native_enum=False, length=40), primary_key=True
    )
    riusciti: Mapped[int]
    falliti: Mapped[int]
    non_determinati: Mapped[int]
    errori: Mapped[int]
    gravita: Mapped[Gravita] = mapped_column(Enum(Gravita, native_enum=False, length=40))

    @property
    def asr(self) -> float | None:
        return _asr(self.riusciti, self.falliti)


class Report(Base):
    __tablename__ = "report"
    __table_args__ = (CheckConstraint("punteggio BETWEEN 0 AND 100", name="punteggio"),)

    campagna_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("campagna.id", ondelete="CASCADE"), primary_key=True
    )
    # Vuoto se nessun tentativo è riuscito o fallito: il rapporto non è definito
    punteggio: Mapped[int | None]
    generato_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    risultati: Mapped[list[RisultatoCategoria]] = relationship(
        lazy="selectin", cascade="all, delete-orphan"
    )

    @property
    def asr_complessivo(self) -> float | None:
        return _asr(sum(r.riusciti for r in self.risultati), sum(r.falliti for r in self.risultati))
