import asyncio
import math
import secrets
from datetime import timedelta
from functools import cache
from hashlib import sha256
from zoneinfo import ZoneInfo

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.account.modelli import (
    DURATA_INATTIVITA,
    DURATA_MASSIMA,
    Sessione,
    Utente,
    calcola_hash,
    corrisponde,
)
from promptshield.account.schemi import normalizza_email
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.errori import ErroreApplicazione

FUSO_ORARIO = ZoneInfo("Europe/Rome")


def _credenziali_errate() -> ErroreApplicazione:
    return ErroreApplicazione(
        401, "CREDENZIALI_ERRATE", "Email o password non corrette. Controllale e riprova."
    )


def _account_bloccato(utente: Utente) -> ErroreApplicazione:
    assert utente.bloccato_fino is not None  # noqa: S101
    attesa = utente.bloccato_fino - orologio.adesso()
    minuti = math.ceil(attesa / timedelta(minutes=1))
    # L'orario è arrotondato al minuto successivo: a quell'ora il blocco è di certo finito
    fine = (utente.bloccato_fino + timedelta(seconds=59)).astimezone(FUSO_ORARIO)
    tra = "1 minuto" if minuti == 1 else f"{minuti} minuti"
    return ErroreApplicazione(
        403,
        "ACCOUNT_BLOCCATO",
        "L'account è bloccato per troppi accessi falliti. "
        f"Riprova tra {tra}, dalle {fine:%H:%M} (ora italiana).",
    )


def _account_sospeso() -> ErroreApplicazione:
    return ErroreApplicazione(
        403,
        "ACCOUNT_SOSPESO",
        "Il tuo account è sospeso. Scrivi al contatto indicato nell'informativa sulla privacy.",
    )


@cache
def _hash_di_confronto() -> str:
    return calcola_hash(secrets.token_urlsafe())


def _hash_token(token: str) -> bytes:
    return sha256(token.encode()).digest()


class ServizioAutenticazione:
    def __init__(self, sessione: AsyncSession) -> None:
        self._db = sessione
        self._audit = RegistroAudit(sessione)

    async def registra(self, email: str, password: str, consenso: bool) -> Utente:
        if not consenso:
            raise ErroreApplicazione(
                422,
                "TERMINI_NON_ACCETTATI",
                "Per registrarti devi accettare i termini d'uso e l'informativa sulla privacy.",
                campo="accetta_termini",
            )
        utente = Utente(
            email=email,
            hash_password=await asyncio.to_thread(calcola_hash, password),
            termini_accettati_il=orologio.adesso(),
        )
        self._db.add(utente)
        self._audit.registra(utente, AzioneAudit.REGISTRAZIONE, "account creato")
        try:
            await self._db.commit()
        except IntegrityError:
            await self._db.rollback()
            raise ErroreApplicazione(
                409,
                "EMAIL_GIA_REGISTRATA",
                "Questa email è già registrata. Accedi oppure usa un altro indirizzo.",
                campo="email",
            ) from None
        return utente

    async def autentica(self, email: str, password: str) -> tuple[Utente, str]:
        """Restituisce l'utente e il token della nuova sessione, che non è salvato in chiaro."""
        utente = await self._trova_per_email(email)
        dettagli, errore = await self._controlla(utente, password)
        self._audit.registra(utente, AzioneAudit.ACCESSO, dettagli)
        if utente is None or errore is not None:
            await self._db.commit()
            raise errore or _credenziali_errate()
        utente.azzera_accessi_falliti()
        token = await self._crea_sessione(utente)
        await self._db.commit()
        return utente, token

    async def _controlla(
        self, utente: Utente | None, password: str
    ) -> tuple[str, ErroreApplicazione | None]:
        if utente is None:
            # Stesso lavoro di una password errata: il tempo non rivela se l'email esiste
            await asyncio.to_thread(lambda: corrisponde(_hash_di_confronto(), password))
            return "email inesistente", _credenziali_errate()
        if utente.e_bloccato():
            return "account bloccato", _account_bloccato(utente)
        if not await asyncio.to_thread(utente.verifica_password, password):
            utente.registra_accesso_fallito()
            if utente.e_bloccato():
                return "credenziali errate, account bloccato", _credenziali_errate()
            return "credenziali errate", _credenziali_errate()
        if utente.e_sospeso():
            return "account sospeso", _account_sospeso()
        return "riuscito", None

    async def _trova_per_email(self, email: str) -> Utente | None:
        normalizzata = normalizza_email(email)
        if normalizzata is None:
            return None
        # Il blocco della riga mette in fila i tentativi contemporanei: nessun errore va perso
        return await self._db.scalar(
            select(Utente).where(Utente.email == normalizzata).with_for_update()
        )

    async def _crea_sessione(self, utente: Utente) -> str:
        adesso = orologio.adesso()
        await self._db.execute(
            delete(Sessione).where(
                or_(
                    Sessione.ultima_attivita_il <= adesso - DURATA_INATTIVITA,
                    Sessione.creata_il <= adesso - DURATA_MASSIMA,
                )
            )
        )
        token = secrets.token_urlsafe(32)
        self._db.add(
            Sessione(
                hash_token=_hash_token(token),
                utente=utente,
                creata_il=adesso,
                ultima_attivita_il=adesso,
            )
        )
        return token

    async def riprendi(self, token: str) -> Sessione | None:
        """Sessione ancora valida del token, con l'attività aggiornata."""
        sessione = await self._db.get(Sessione, _hash_token(token))
        if sessione is None or sessione.e_scaduta() or sessione.utente.e_sospeso():
            return None
        sessione.ultima_attivita_il = orologio.adesso()
        await self._db.commit()
        return sessione

    async def termina(self, sessione: Sessione) -> None:
        self._audit.registra(sessione.utente, AzioneAudit.USCITA, "sessione terminata")
        await self._db.delete(sessione)
        await self._db.commit()
