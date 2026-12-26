import asyncio
import math
import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from functools import cache
from hashlib import sha256

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.account.modelli import (
    DURATA_INATTIVITA,
    DURATA_LINK_RECUPERO,
    DURATA_MASSIMA,
    Amministratore,
    Sessione,
    Utente,
    calcola_hash,
    corrisponde,
)
from promptshield.account.posta import PostaRecupero
from promptshield.account.schemi import normalizza_email
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.enumerazioni import StatoAccount
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione


def _credenziali_errate() -> ErroreApplicazione:
    return ErroreApplicazione(
        401, "CREDENZIALI_ERRATE", "Email o password non corrette. Controllale e riprova."
    )


def _account_bloccato(utente: Utente) -> ErroreApplicazione:
    assert utente.bloccato_fino is not None  # noqa: S101
    attesa = utente.bloccato_fino - orologio.adesso()
    minuti = math.ceil(attesa / timedelta(minutes=1))
    # L'orario è arrotondato al minuto successivo: a quell'ora il blocco è di certo finito
    fine = (utente.bloccato_fino + timedelta(seconds=59)).astimezone(orologio.FUSO_ORARIO)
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

    async def riprendi(self, token: str, *, automatica: bool = False) -> Sessione | None:
        """Sessione ancora valida del token. Una richiesta automatica, partita dalla pagina, non
        conta come attività: una pagina lasciata aperta non tiene viva la sessione (RNF-SIC-02)."""
        sessione = await self._db.get(Sessione, _hash_token(token))
        if sessione is None or sessione.e_scaduta() or sessione.utente.e_sospeso():
            return None
        if not automatica:
            sessione.ultima_attivita_il = orologio.adesso()
        await self._db.commit()
        return sessione

    async def termina(self, sessione: Sessione) -> None:
        self._audit.registra(sessione.utente, AzioneAudit.USCITA, "sessione terminata")
        await self._db.delete(sessione)
        await self._db.commit()

    async def recupera_password(self, email: str, posta: PostaRecupero) -> None:
        """Invia il link se l'account esiste; il token precedente non vale più."""
        utente = await self._trova_per_email(email)
        if utente is None:
            return
        token = secrets.token_urlsafe(32)
        utente.hash_token_recupero = _hash_token(token)
        utente.token_scade_il = orologio.adesso() + DURATA_LINK_RECUPERO
        self._audit.registra(utente, AzioneAudit.RECUPERO_PASSWORD, "link richiesto")
        await self._db.commit()
        await asyncio.to_thread(posta.invia_link, utente.email, token)

    async def reimposta_password(self, token: str, nuova: str) -> None:
        # Il blocco della riga rende il link monouso anche con due richieste contemporanee
        utente = await self._db.scalar(
            select(Utente).where(Utente.hash_token_recupero == _hash_token(token)).with_for_update()
        )
        if utente is None or not utente.link_valido():
            raise ErroreApplicazione(
                400,
                "LINK_NON_VALIDO",
                "Il link non è valido: è scaduto o è già stato usato. Chiedine uno nuovo.",
            )
        utente.hash_password = await asyncio.to_thread(calcola_hash, nuova)
        utente.hash_token_recupero = None
        utente.token_scade_il = None
        await self._db.execute(delete(Sessione).where(Sessione.utente_id == utente.id))
        self._audit.registra(utente, AzioneAudit.REIMPOSTAZIONE_PASSWORD, "password cambiata")
        await self._db.commit()

    async def elimina_account(self, utente: Utente, password: str) -> None:
        async def conferma(bloccato: Utente) -> None:
            if bloccato.e_bloccato():
                raise _account_bloccato(bloccato)
            if not await asyncio.to_thread(bloccato.verifica_password, password):
                # Conta come accesso fallito: una sessione lasciata aperta non dà tentativi infiniti
                bloccato.registra_accesso_fallito()
                await self._db.commit()
                raise ErroreApplicazione(
                    403,
                    "PASSWORD_ERRATA",
                    "La password non è corretta. Controllala e riprova.",
                    campo="password",
                )

        if not await self._elimina(utente, "eliminato dall'utente", conferma):
            raise ErroreApplicazione(401, *ERRORI_HTTP[401])

    async def cancella_su_richiesta(self, email: str) -> bool:
        """Eliminazione decisa da chi gestisce l'installazione. Falso se l'account non esiste."""
        utente = await self._db.scalar(
            select(Utente).where(Utente.email == normalizza_email(email))
        )
        return utente is not None and await self._elimina(utente, "eliminato su richiesta")

    async def _elimina(
        self,
        utente: Utente,
        dettagli: str,
        conferma: Callable[[Utente], Awaitable[None]] | None = None,
    ) -> bool:
        """Con l'utente la base dati elimina anche sessioni, bersagli e campagne (CASCADE)."""
        amministratori = (
            await blocca_amministratori_attivi(self._db)
            if isinstance(utente, Amministratore)
            else []
        )
        bloccato = await self._db.scalar(
            select(Utente)
            .where(Utente.id == utente.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if bloccato is None:
            return False
        if conferma is not None:
            await conferma(bloccato)
        if amministratori == [bloccato.id]:
            raise ErroreApplicazione(
                409,
                "ULTIMO_AMMINISTRATORE",
                "È l'unico amministratore attivo: senza, nessuno potrebbe gestire la piattaforma. "
                "L'account non si può eliminare.",
            )
        await self._audit.rendi_anonime(bloccato)
        self._audit.registra(None, AzioneAudit.ELIMINAZIONE_ACCOUNT, dettagli)
        await self._db.execute(
            delete(Utente)
            .where(Utente.id == bloccato.id)
            .execution_options(synchronize_session=False)
        )
        await self._db.commit()
        return True


async def blocca_amministratori_attivi(sessione: AsyncSession) -> list[uuid.UUID]:
    """Id degli amministratori attivi, con le righe bloccate: due che si eliminano o si sospendono
    insieme vanno uno dopo l'altro.

    Con key_share chi scrive nel registro di audit a nome di un amministratore non resta in attesa:
    con il blocco pieno una sospensione e una riattivazione si aspettavano a vicenda."""
    return list(
        await sessione.scalars(
            select(Amministratore.id)
            .where(Amministratore.stato == StatoAccount.ATTIVO)
            .order_by(Amministratore.id)
            .with_for_update(key_share=True)
        )
    )
