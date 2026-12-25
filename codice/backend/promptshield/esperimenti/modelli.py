import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield import orologio
from promptshield.basedati import Base
from promptshield.bersagli.modelli import Bersaglio
from promptshield.campagne.modelli import Tentativo
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Esito, Intensita
from promptshield.esperimenti.accordo import ESITI, Accordo, calcola_accordo


class VoceCampione(Base):
    __tablename__ = "voce_campione"
    __table_args__ = (
        UniqueConstraint("campione_id", "numero"),
        UniqueConstraint("campione_id", "tentativo_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    campione_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("campione_valutazione.id", ondelete="CASCADE")
    )
    tentativo_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tentativo.id", ondelete="CASCADE"))
    numero: Mapped[int]
    etichetta_umana: Mapped[Esito | None] = mapped_column(Enum(Esito, native_enum=False, length=40))
    autore: Mapped[str | None] = mapped_column(String(200))
    # Esito del giudice per modello: alla creazione c'è solo il modello originale
    esiti_per_modello: Mapped[dict[str, str]] = mapped_column(JSONB)

    tentativo: Mapped[Tentativo] = relationship(lazy="joined", innerjoin=True)


class CampioneValutazione(Base):
    __tablename__ = "campione_valutazione"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(200))
    creato_il: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: orologio.adesso()
    )
    autore_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utente.id", ondelete="CASCADE"), index=True
    )

    voci: Mapped[list[VoceCampione]] = relationship(order_by="VoceCampione.numero")

    def accordo(self, modello: str) -> Accordo:
        """Accordo sulle voci etichettate il cui esito di `modello` è RIUSCITO o FALLITO."""
        return calcola_accordo(
            (voce.etichetta_umana, Esito(voce.esiti_per_modello[modello]))
            for voce in self.voci
            if voce.etichetta_umana is not None and voce.esiti_per_modello.get(modello) in ESITI
        )


class StatoEsperimento(StrEnum):
    IN_CORSO = "IN_CORSO"
    CONCLUSO = "CONCLUSO"
    FERMATO = "FERMATO"


class Esperimento(Base):
    """La stessa campagna sul chatbot dimostrativo, una volta per configurazione di difese."""

    __tablename__ = "esperimento"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(200))
    creato_il: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: orologio.adesso()
    )
    autore_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utente.id", ondelete="CASCADE"), index=True
    )
    bersaglio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bersaglio.id", ondelete="CASCADE"), index=True
    )
    categorie: Mapped[list[str]] = mapped_column(JSONB)
    intensita: Mapped[Intensita] = mapped_column(Enum(Intensita, native_enum=False, length=40))
    ripetizioni: Mapped[int]
    seme: Mapped[int]
    # Una per tutte le campagne, anche se intanto il catalogo cambia: le differenze di ASR
    # devono dipendere solo dalle difese
    versione_catalogo: Mapped[int] = mapped_column(ForeignKey("versione_catalogo.numero"))
    # Di ogni campagna: il seme e la configurazione sono gli stessi per tutte
    richieste: Mapped[int]
    configurazioni: Mapped[list[dict[str, bool]]] = mapped_column(JSONB)
    # Da rimettere sul chatbot alla fine, anche dopo un riavvio della piattaforma
    difese_precedenti: Mapped[dict[str, bool]] = mapped_column(JSONB)
    stato: Mapped[StatoEsperimento] = mapped_column(
        Enum(StatoEsperimento, native_enum=False, length=40), default=StatoEsperimento.IN_CORSO
    )
    motivo: Mapped[str | None] = mapped_column(Text)

    bersaglio: Mapped[Bersaglio] = relationship(lazy="joined", innerjoin=True)

    @property
    def difese(self) -> list[ConfigurazioneDifesa]:
        return [ConfigurazioneDifesa.model_validate(c) for c in self.configurazioni]
