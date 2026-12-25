import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.basedati import Base


class VoceAudit(Base):
    __tablename__ = "voce_audit"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    istante: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: orologio.adesso(), index=True
    )
    azione: Mapped[str] = mapped_column(String(50))
    dettagli: Mapped[str] = mapped_column(Text)
    # Vuoto per un accesso con email inesistente o se l'account è stato eliminato
    autore_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("utente.id", ondelete="SET NULL"), index=True
    )

    autore: Mapped[Utente | None] = relationship()
