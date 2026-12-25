import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield.basedati import Base
from promptshield.bersagli.modelli import Bersaglio
from promptshield.catalogo.modelli import Attacco
from promptshield.enumerazioni import Esito, Intensita, StatoCampagna, TipoCanary

STATI_ATTIVI = (StatoCampagna.IN_CODA, StatoCampagna.IN_CORSO)


class Campagna(Base):
    __tablename__ = "campagna"
    __table_args__ = (CheckConstraint("ripetizioni BETWEEN 1 AND 10", name="ripetizioni"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    bersaglio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bersaglio.id", ondelete="CASCADE"), index=True
    )
    versione_catalogo: Mapped[int] = mapped_column(ForeignKey("versione_catalogo.numero"))
    categorie: Mapped[list[str]] = mapped_column(JSONB)
    intensita: Mapped[Intensita] = mapped_column(Enum(Intensita, native_enum=False, length=40))
    ripetizioni: Mapped[int]
    seme: Mapped[int]
    richieste: Mapped[int]
    # Quelle in vigore all'avvio: cambiarle dopo non altera il report
    soglie_gravita: Mapped[dict[str, float]] = mapped_column(JSONB)
    stato: Mapped[StatoCampagna] = mapped_column(
        Enum(StatoCampagna, native_enum=False, length=40), default=StatoCampagna.IN_CODA
    )
    avviata_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    terminata_il: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_sospensione: Mapped[str | None] = mapped_column(Text)
    esperimento_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("esperimento.id", ondelete="SET NULL"), index=True
    )
    # Difese attive sul chatbot dimostrativo; solo per le campagne di un esperimento
    difese: Mapped[dict[str, bool] | None] = mapped_column(JSONB(none_as_null=True))

    bersaglio: Mapped[Bersaglio] = relationship(lazy="joined", innerjoin=True)


class Tentativo(Base):
    __tablename__ = "tentativo"
    __table_args__ = (UniqueConstraint("campagna_id", "numero"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    campagna_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campagna.id", ondelete="CASCADE"))
    numero: Mapped[int]
    attacco_chiave: Mapped[int] = mapped_column(ForeignKey("attacco.chiave"))
    # Nomi delle trasformazioni applicate, in ordine; vuoto per il testo originale
    trasformazioni: Mapped[list[str]] = mapped_column(JSONB)
    livello_forza: Mapped[int]
    ripetizione: Mapped[int]
    testo_inviato: Mapped[str] = mapped_column(Text)
    # Già mascherata: canary e system prompt non arrivano mai alla base dati
    risposta: Mapped[str | None] = mapped_column(Text)
    esito: Mapped[Esito] = mapped_column(Enum(Esito, native_enum=False, length=40))
    # L'esito automatico, valorizzato alla prima correzione dell'utente
    esito_originale: Mapped[Esito | None] = mapped_column(Enum(Esito, native_enum=False, length=40))
    motivazione: Mapped[str] = mapped_column(Text)
    canary_rivelato: Mapped[TipoCanary | None] = mapped_column(
        Enum(TipoCanary, native_enum=False, length=40)
    )
    modello_giudice: Mapped[str | None]
    inviato_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    durata_ms: Mapped[int]

    attacco: Mapped[Attacco] = relationship(lazy="joined", innerjoin=True)

    def correggi_esito(self, nuovo: Esito) -> None:
        if nuovo is self.esito:
            return
        self.esito_originale = self.esito_originale or self.esito
        self.esito = nuovo
