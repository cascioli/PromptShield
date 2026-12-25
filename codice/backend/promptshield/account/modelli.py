import uuid
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import DateTime, Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from promptshield import orologio
from promptshield.basedati import Base
from promptshield.enumerazioni import StatoAccount

ERRORI_PRIMA_DEL_BLOCCO = 5
FINESTRA_ERRORI = timedelta(minutes=10)
DURATA_BLOCCO = timedelta(minutes=15)
DURATA_INATTIVITA = timedelta(minutes=30)
DURATA_MASSIMA = timedelta(hours=24)
DURATA_LINK_RECUPERO = timedelta(minutes=30)

# Argon2id con i parametri a memoria ridotta della RFC 9106, predefiniti della libreria
_argon2 = PasswordHasher()


def calcola_hash(password: str) -> str:
    return _argon2.hash(password)


def corrisponde(hash_password: str, password: str) -> bool:
    try:
        return _argon2.verify(hash_password, password)
    except VerifyMismatchError:
        return False


class Utente(Base):
    __tablename__ = "utente"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    hash_password: Mapped[str] = mapped_column(String(255))
    stato: Mapped[StatoAccount] = mapped_column(
        Enum(StatoAccount, native_enum=False, create_constraint=True, name="stato"),
        default=StatoAccount.ATTIVO,
    )
    ruolo: Mapped[str] = mapped_column(String(20))
    termini_accettati_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Istanti degli errori recenti: servono tutti perché la finestra di 10 minuti è scorrevole
    accessi_falliti_il: Mapped[list[datetime]] = mapped_column(
        ARRAY(DateTime(timezone=True)), default=list
    )
    bloccato_fino: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # SHA-256 del token nel link: presente solo durante un recupero della password
    hash_token_recupero: Mapped[bytes | None] = mapped_column(unique=True)
    token_scade_il: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __mapper_args__ = {"polymorphic_on": "ruolo", "polymorphic_identity": "UTENTE"}  # noqa: RUF012

    def verifica_password(self, password: str) -> bool:
        return corrisponde(self.hash_password, password)

    def registra_accesso_fallito(self) -> None:
        adesso = orologio.adesso()
        recenti = [i for i in self.accessi_falliti_il if adesso - i <= FINESTRA_ERRORI]
        self.accessi_falliti_il = [*recenti, adesso]
        if len(self.accessi_falliti_il) >= ERRORI_PRIMA_DEL_BLOCCO:
            self.bloccato_fino = adesso + DURATA_BLOCCO
            self.accessi_falliti_il = []

    def azzera_accessi_falliti(self) -> None:
        self.accessi_falliti_il = []
        self.bloccato_fino = None

    def e_bloccato(self) -> bool:
        return self.bloccato_fino is not None and orologio.adesso() < self.bloccato_fino

    def link_valido(self) -> bool:
        return self.token_scade_il is not None and orologio.adesso() < self.token_scade_il

    def e_sospeso(self) -> bool:
        return self.stato is StatoAccount.SOSPESO


class Amministratore(Utente):
    __mapper_args__ = {"polymorphic_identity": "AMMINISTRATORE"}  # noqa: RUF012


class Sessione(Base):
    __tablename__ = "sessione"

    # SHA-256 del valore nel cookie: chi legge la base dati non può riusare la sessione
    hash_token: Mapped[bytes] = mapped_column(primary_key=True)
    utente_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utente.id", ondelete="CASCADE"), index=True
    )
    creata_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ultima_attivita_il: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    utente: Mapped[Utente] = relationship(lazy="joined", innerjoin=True)

    def e_scaduta(self) -> bool:
        adesso = orologio.adesso()
        return (
            adesso - self.ultima_attivita_il >= DURATA_INATTIVITA
            or adesso - self.creata_il >= DURATA_MASSIMA
        )
