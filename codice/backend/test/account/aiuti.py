"""Aiuti dei test del modulo account: richieste HTTP, cookie e lettura della base dati.

I test passano dall'API HTTP. La base dati si legge solo dove il requisito lo chiede
(RNF-SIC-02: ispezione della base dati; RF-ADM-03: registro di audit).
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from promptshield.app import crea_app
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import StatoAccount
from test.supporto.account import PASSWORD

NOME_COOKIE = "__Host-sessione"
EMAIL = "utente@example.org"
EMAIL_SECONDO = "secondo@example.org"
EMAIL_INESISTENTE = "inesistente@example.org"
PASSWORD_SBAGLIATA = "password-sbagliata-di-prova"
PASSWORD_CORTA = "segreto-und"  # 11 caratteri
PASSWORD_128 = "abcdefgh" * 16  # 128 caratteri
PASSWORD_129 = PASSWORD_128 + "x"  # 129 caratteri

CONTENUTO_TABELLE = (
    "SELECT CAST(t AS text) FROM utente AS t",
    "SELECT CAST(t AS text) FROM sessione AS t",
    "SELECT CAST(t AS text) FROM voce_audit AS t",
)


async def registra(
    client: httpx.AsyncClient,
    email: str,
    password: str = PASSWORD,
    accetta_termini: bool | None = True,
) -> httpx.Response:
    corpo: dict[str, Any] = {"email": email, "password": password}
    if accetta_termini is not None:
        corpo["accetta_termini"] = accetta_termini
    return await client.post("/api/account/registrazione", json=corpo)


async def registra_utente(client: httpx.AsyncClient, email: str = EMAIL) -> str:
    """Registra un account con la password di prova e restituisce il suo id."""
    risposta = await registra(client, email)
    assert risposta.status_code == 201, risposta.text
    return str(risposta.json()["id"])


async def accedi(client: httpx.AsyncClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return await client.post("/api/account/accesso", json={"email": email, "password": password})


def errore_di(risposta: httpx.Response, stato: int) -> dict[str, Any]:
    """Controlla lo stato e restituisce il blocco 'errore' della risposta."""
    assert risposta.status_code == stato, risposta.text
    return dict(risposta.json()["errore"])


def _riga_cookie(risposta: httpx.Response) -> str:
    for riga in risposta.headers.get_list("set-cookie"):
        if riga.partition("=")[0] == NOME_COOKIE:
            return riga
    raise AssertionError("cookie di sessione assente nella risposta")


def valore_cookie(risposta: httpx.Response) -> str:
    return _riga_cookie(risposta).split(";", 1)[0].partition("=")[2]


def attributi_cookie(risposta: httpx.Response) -> dict[str, str]:
    """Attributi del Set-Cookie di sessione, con il nome in minuscolo."""
    attributi: dict[str, str] = {}
    for parte in _riga_cookie(risposta).split(";")[1:]:
        nome, _, valore = parte.strip().partition("=")
        attributi[nome.lower()] = valore
    return attributi


async def righe(
    sessione: AsyncSession, query: str, parametri: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    risultato = await sessione.execute(text(query), parametri or {})
    return [dict(riga) for riga in risultato.mappings()]


async def contenuto_account(sessione: AsyncSession) -> str:
    """Tutte le colonne di utente, sessione e voce_audit, come testo."""
    testi: list[str] = []
    for query in CONTENUTO_TABELLE:
        risultato = await sessione.execute(text(query))
        testi.extend(str(riga[0]) for riga in risultato)
    return "\n".join(testi)


async def hash_di(sessione: AsyncSession, email: str) -> str:
    valore = await sessione.scalar(
        text("SELECT hash_password FROM utente WHERE email = :email"), {"email": email}
    )
    assert isinstance(valore, str)
    return valore


async def numero_amministratori(sessione: AsyncSession) -> int:
    conteggio = await sessione.scalar(
        text("SELECT count(*) FROM utente WHERE CAST(ruolo AS text) = 'AMMINISTRATORE'")
    )
    return int(conteggio or 0)


async def voci_audit(sessione: AsyncSession) -> list[dict[str, Any]]:
    """Tutte le voci di audit in ordine di istante (il tempo simulato avanza a ogni passo)."""
    return await righe(
        sessione,
        "SELECT CAST(azione AS text) AS azione, dettagli, autore_id, istante "
        "FROM voce_audit ORDER BY istante",
    )


async def imposta_stato(sessione: AsyncSession, email: str, stato: StatoAccount) -> None:
    await sessione.execute(update(Utente).where(Utente.email == email).values(stato=stato))
    await sessione.commit()


@asynccontextmanager
async def app_con_client(configurazione: Configurazione) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione avviata con questa configurazione, come al primo avvio del fixture `app`."""
    applicazione: FastAPI = crea_app(configurazione)
    async with applicazione.router.lifespan_context(applicazione):
        trasporto = httpx.ASGITransport(app=applicazione, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=trasporto, base_url="https://promptshield.test"
        ) as c:
            yield c


def id_valido(valore: object) -> bool:
    try:
        uuid.UUID(str(valore))
    except ValueError:
        return False
    return True
