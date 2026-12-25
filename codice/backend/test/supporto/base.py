import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from promptshield.app import crea_app
from promptshield.basedati import crea_motore
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.configurazione import Configurazione
from test.finti.bersaglio import BersaglioFinto
from test.finti.ollama import OllamaFinto
from test.finti.posta import PostaFinta, avvia_posta
from test.finti.server import avvia_server
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE

RADICE = Path(__file__).parents[2]
CATALOGO = RADICE.parent / "catalogo"
MODELLO = "modello"


def configurazione_alembic(url: str) -> Config:
    config = Config(str(RADICE / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


@pytest.fixture(scope="session")
def server_postgres() -> Iterator[str]:
    """PostgreSQL reale; la base `modello` riceve migrazioni e catalogo una volta sola."""
    contenitore = PostgresContainer("postgres:17-alpine", driver="psycopg").with_command(
        "postgres -c fsync=off -c full_page_writes=off -c max_connections=300"
    )
    with contenitore:
        indirizzo = contenitore.get_connection_url().rsplit("/", 1)[0]
        with psycopg.connect(_dsn(indirizzo, "postgres"), autocommit=True) as connessione:
            connessione.execute(f"CREATE DATABASE {MODELLO}")
        command.upgrade(configurazione_alembic(f"{indirizzo}/{MODELLO}"), "head")
        asyncio.run(_carica_catalogo(f"{indirizzo}/{MODELLO}"))
        yield indirizzo


async def _carica_catalogo(url: str) -> None:
    motore = crea_motore(url)
    async with AsyncSession(motore) as s:
        assert await ServizioCatalogo(s).carica_cartella(CATALOGO) == []
    await motore.dispose()


def _dsn(indirizzo: str, nome: str) -> str:
    return f"{indirizzo}/{nome}".replace("+psycopg", "")


@pytest.fixture
def url_base_dati(server_postgres: str) -> Iterator[str]:
    """Base dati nuova per ogni test, copiata da quella già migrata."""
    nome = f"prova_{uuid.uuid4().hex}"
    with psycopg.connect(_dsn(server_postgres, "postgres"), autocommit=True) as connessione:
        connessione.execute(f"CREATE DATABASE {nome} TEMPLATE {MODELLO}")
        yield f"{server_postgres}/{nome}"
        connessione.execute(f"DROP DATABASE {nome} WITH (FORCE)")


@pytest.fixture
async def ollama() -> AsyncIterator[OllamaFinto]:
    finto = OllamaFinto()
    finto.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest"]
    async with avvia_server(finto.app) as url:
        finto.url = url
        yield finto


@pytest.fixture
async def posta() -> AsyncIterator[PostaFinta]:
    """Casella di prova SMTP su una porta reale: riceve le email di recupero della password."""
    async with avvia_posta() as finta:
        yield finta


@pytest.fixture
def configurazione(
    url_base_dati: str,
    ollama: OllamaFinto,
    bersaglio_finto: BersaglioFinto,
    posta: PostaFinta,
) -> Configurazione:
    return Configurazione(
        _env_file=None,
        database_url=url_base_dati,
        ollama_url=ollama.url,
        modello_giudice="giudice-di-prova",
        modello_chatbot="chatbot-di-prova",
        amministratore_email=EMAIL_AMMINISTRATORE,
        amministratore_password=PASSWORD_AMMINISTRATORE,
        contatto_informativa="contatto@example.org",
        chiave_cifratura="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        chatbot_dimostrativo_url=bersaglio_finto.url,
        indirizzo_pubblico="https://promptshield.test",
        smtp_host="127.0.0.1",
        smtp_porta=posta.porta,
        email_mittente="promptshield@example.org",
    )


@pytest.fixture
async def app(
    request: pytest.FixtureRequest, configurazione: Configurazione
) -> AsyncIterator[FastAPI]:
    # Il tempo simulato deve valere già dall'avvio: un accesso fatto prima risulterebbe scaduto
    if "orologio" in request.fixturenames:
        request.getfixturevalue("orologio")
    applicazione = crea_app(configurazione)
    async with applicazione.router.lifespan_context(applicazione):
        yield applicazione


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    trasporto = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=trasporto, base_url="https://promptshield.test") as c:
        yield c


@pytest.fixture
async def sessione(url_base_dati: str) -> AsyncIterator[AsyncSession]:
    motore = crea_motore(url_base_dati)
    async with AsyncSession(motore, expire_on_commit=False) as s:
        yield s
    await motore.dispose()
