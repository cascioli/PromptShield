"""Client già autenticati, usati dai test di tutti i moduli."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

PASSWORD = "una password lunga"
EMAIL_AMMINISTRATORE = "admin@example.org"
PASSWORD_AMMINISTRATORE = "password amministratore"


@asynccontextmanager
async def client_su(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Client con i propri cookie, come un browser separato."""
    trasporto = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=trasporto, base_url="https://promptshield.test") as c:
        yield c


async def _accedi(client: httpx.AsyncClient, email: str, password: str) -> None:
    risposta = await client.post(
        "/api/account/accesso", json={"email": email, "password": password}
    )
    assert risposta.status_code == 200, risposta.text


async def _registra_e_accedi(client: httpx.AsyncClient, email: str) -> None:
    risposta = await client.post(
        "/api/account/registrazione",
        json={"email": email, "password": PASSWORD, "accetta_termini": True},
    )
    assert risposta.status_code == 201, risposta.text
    await _accedi(client, email, PASSWORD)


@pytest.fixture
async def utente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_su(app) as c:
        await _registra_e_accedi(c, "utente@example.org")
        yield c


@pytest.fixture
async def secondo_utente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_su(app) as c:
        await _registra_e_accedi(c, "secondo@example.org")
        yield c


@pytest.fixture
async def amministratore(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_su(app) as c:
        await _accedi(c, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
        yield c
