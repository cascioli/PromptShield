from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from promptshield.basedati import crea_motore
from promptshield.configurazione import Configurazione, leggi_configurazione
from promptshield.errori import RispostaErrore, registra_gestori
from promptshield.moduli import importa_dai_moduli
from promptshield.ollama import ClientOllama


def crea_app(configurazione: Configurazione | None = None) -> FastAPI:
    configurazione = configurazione or leggi_configurazione()
    importa_dai_moduli("modelli")

    @asynccontextmanager
    async def ciclo_di_vita(app: FastAPI) -> AsyncIterator[None]:
        motore = crea_motore(configurazione.database_url)
        app.state.configurazione = configurazione
        app.state.sessioni = async_sessionmaker(motore, expire_on_commit=False)
        app.state.ollama = ClientOllama(configurazione.ollama_url)
        try:
            yield
        finally:
            await app.state.ollama.chiudi()
            await motore.dispose()

    app = FastAPI(
        title="PromptShield",
        version="0.1.0",
        summary="Test automatico della sicurezza di chatbot basati su LLM",
        openapi_url="/api/openapi.json",
        # Le pagine interattive caricano script da siti esterni
        docs_url=None,
        redoc_url=None,
        lifespan=ciclo_di_vita,
    )
    registra_gestori(app)
    for modulo in importa_dai_moduli("rotte"):
        app.include_router(
            modulo.rotte,
            prefix="/api",
            responses={"4XX": {"model": RispostaErrore}, "5XX": {"model": RispostaErrore}},
        )
    return app
