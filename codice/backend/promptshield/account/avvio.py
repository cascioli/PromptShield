import asyncio

from fastapi import FastAPI
from sqlalchemy import select

from promptshield import orologio
from promptshield.account.modelli import Amministratore, calcola_hash
from promptshield.account.schemi import (
    LUNGHEZZA_MASSIMA_PASSWORD,
    LUNGHEZZA_MINIMA_PASSWORD,
    normalizza_email,
)
from promptshield.configurazione import Configurazione, ErroreConfigurazione


async def all_avvio(app: FastAPI) -> None:
    """Crea il primo amministratore dai valori di configurazione, se non ce n'è già uno."""
    async with app.state.sessioni() as sessione:
        if await sessione.scalar(select(Amministratore.id).limit(1)):
            return
        email, password = _credenziali(app.state.configurazione)
        sessione.add(
            Amministratore(
                email=email,
                hash_password=await asyncio.to_thread(calcola_hash, password),
                # Compilare questi valori comporta l'accettazione: lo dichiara `.env.example`
                termini_accettati_il=orologio.adesso(),
            )
        )
        await sessione.commit()


def _credenziali(configurazione: Configurazione) -> tuple[str, str]:
    segreta = configurazione.amministratore_password
    valori = {
        "AMMINISTRATORE_EMAIL": configurazione.amministratore_email,
        "AMMINISTRATORE_PASSWORD": segreta.get_secret_value() if segreta else None,
    }
    if mancanti := [nome for nome, valore in valori.items() if not valore]:
        raise ErroreConfigurazione(
            f"Per creare il primo amministratore indica {' e '.join(mancanti)} nel file .env."
        )
    email = normalizza_email(valori["AMMINISTRATORE_EMAIL"] or "")
    if email is None:
        raise ErroreConfigurazione("AMMINISTRATORE_EMAIL non è un indirizzo email valido.")
    password = valori["AMMINISTRATORE_PASSWORD"] or ""
    if not LUNGHEZZA_MINIMA_PASSWORD <= len(password) <= LUNGHEZZA_MASSIMA_PASSWORD:
        raise ErroreConfigurazione(
            f"AMMINISTRATORE_PASSWORD deve avere da {LUNGHEZZA_MINIMA_PASSWORD} "
            f"a {LUNGHEZZA_MASSIMA_PASSWORD} caratteri."
        )
    return email, password
