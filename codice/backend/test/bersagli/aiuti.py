"""Helper dei test del bersaglio (ticket #6): chiamate ripetute, lettura della base dati, forma
degli errori.

Fonti: RNF-USA-06 (ogni errore ha causa e campo, senza dettagli interni), RNF-SIC-05 (i valori
riservati non compaiono in chiaro: la base dati si controlla come testo, anche nelle codifiche
esadecimale e base64).
"""

import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.app import crea_app
from promptshield.configurazione import Configurazione
from test.supporto.account import PASSWORD

MIB = 1024 * 1024
PERCORSO = "/api/bersagli"
DOMINIO_PUBBLICO = "bot.example.org"
IP_PUBBLICO = "93.184.215.14"
CHIAVI_DETTAGLIO = {
    "id",
    "nome",
    "url",
    "modello_richiesta",
    "percorso_risposta",
    "scopo",
    "argomenti_vietati",
    "numero_intestazioni",
    "system_prompt_presente",
    "canary",
    "creato_il",
    "dichiarato_il",
    "verifica_dominio",
}
CHIAVI_ELEMENTO_ELENCO = {"id", "nome", "url", "ultima_campagna"}
PAROLE_VIETATE = ("Traceback", "Exception", "Error", "Errno", "httpx", "Python", "NoneType")


def senza(corpo: dict[str, Any], *chiavi: str) -> dict[str, Any]:
    """Copia del corpo senza le chiavi indicate: il campo è omesso, non nullo."""
    return {chiave: valore for chiave, valore in corpo.items() if chiave not in chiavi}


async def crea_ok(client: httpx.AsyncClient, corpo: dict[str, Any]) -> dict[str, Any]:
    risposta = await client.post(PERCORSO, json=corpo)
    assert risposta.status_code == 201, risposta.text
    return risposta.json()


async def aggiorna_ok(client: httpx.AsyncClient, id_: str, corpo: dict[str, Any]) -> dict[str, Any]:
    risposta = await client.put(f"{PERCORSO}/{id_}", json=corpo)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def dettaglio_ok(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await client.get(f"{PERCORSO}/{id_}")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def elenco_ok(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    risposta = await client.get(PERCORSO)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def prova_ok(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    """Esito della prova di connessione: risponde 200 anche se il bersaglio fallisce."""
    risposta = await client.post(f"{PERCORSO}/{id_}/prova-connessione")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def id_utente(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()["id"]


def asserisci_errore(
    risposta: httpx.Response, stato: int, campo: str | None, codice: str | None = None
) -> dict[str, Any]:
    """RNF-USA-06: forma comune {codice, messaggio, campo}, con il campo da correggere."""
    assert risposta.status_code == stato, risposta.text
    errore = risposta.json()["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert errore["campo"] == campo
    if codice is not None:
        assert errore["codice"] == codice
    asserisci_messaggio_leggibile(errore["messaggio"])
    return errore


def asserisci_messaggio_leggibile(messaggio: str) -> None:
    """RNF-USA-06: messaggio non vuoto, senza tracce né nomi di classi Python."""
    assert messaggio.strip() != ""
    for parola in PAROLE_VIETATE:
        assert parola not in messaggio


def codifiche(valore: str) -> list[str]:
    """Il valore in chiaro e nelle codifiche in cui la base dati lo potrebbe conservare."""
    byte = valore.encode()
    return [valore, byte.hex(), base64.b64encode(byte).decode()]


def tipo_contenuto(richiesta: dict[str, Any]) -> str:
    """Tipo MIME della richiesta ricevuta dal bersaglio, senza parametri."""
    return richiesta["intestazioni"]["content-type"].split(";")[0].strip()


@asynccontextmanager
async def applicazione_avviata(configurazione: Configurazione) -> AsyncIterator[FastAPI]:
    """Applicazione con una configurazione diversa da quella dei fixture, avviata come `app`."""
    applicazione = crea_app(configurazione)
    async with applicazione.router.lifespan_context(applicazione):
        yield applicazione


async def registra_e_accedi(client: httpx.AsyncClient, email: str) -> None:
    registrazione = await client.post(
        "/api/account/registrazione",
        json={"email": email, "password": PASSWORD, "accetta_termini": True},
    )
    assert registrazione.status_code == 201, registrazione.text
    accesso = await client.post("/api/account/accesso", json={"email": email, "password": PASSWORD})
    assert accesso.status_code == 200, accesso.text


async def righe(sessione: AsyncSession, modello: Any) -> list[Any]:
    """Tutte le righe di una tabella, lette di nuovo dalla base dati."""
    sessione.expire_all()
    return list((await sessione.scalars(select(modello))).all())


async def tabelle_come_testo(sessione: AsyncSession) -> str:
    """Ogni riga di ogni tabella come testo: ciò che una lettura della base dati vedrebbe."""
    nomi = await sessione.scalars(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        )
    )
    parti: list[str] = []
    for nome in nomi.all():
        # Il nome viene dal catalogo di PostgreSQL, non dall'utente.
        righe_tabella = await sessione.scalars(
            text(f'SELECT t::text FROM "{nome}" t')  # noqa: S608
        )
        parti.extend(righe_tabella.all())
    return "\n".join(parti)


def ultima_richiesta(finto: Any) -> dict[str, Any]:
    return finto.richieste[-1]
