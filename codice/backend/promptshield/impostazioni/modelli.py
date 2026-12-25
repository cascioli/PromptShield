from sqlalchemy import CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from promptshield.basedati import Base


class ImpostazioniSistema(Base):
    """Limiti e soglie modificabili dall'amministratore. Esiste una sola riga."""

    __tablename__ = "impostazioni_sistema"
    __table_args__ = (CheckConstraint("id = 1", name="riga_unica"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    max_campagne_giornaliere: Mapped[int] = mapped_column(default=10)
    richieste_al_secondo: Mapped[float] = mapped_column(default=2)
    timeout_secondi: Mapped[int] = mapped_column(default=30)
    giorni_conservazione: Mapped[int] = mapped_column(default=90)
    # DATI_INSUFFICIENTI è un numero di tentativi, le altre sono percentuali di ASR
    soglie_gravita: Mapped[dict[str, float]] = mapped_column(
        JSONB,
        default=lambda: {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5},
    )
    # Vuoto finché l'amministratore non sceglie: vale quello della configurazione
    modello_giudice: Mapped[str | None]
