import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from promptshield.basedati import crea_motore
from promptshield.campagne.motore import MotoreCampagne
from promptshield.cifratura import crea_cifratura
from promptshield.configurazione import Configurazione, leggi_configurazione
from promptshield.errori import RispostaErrore, registra_gestori
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.esecutore import EsecutoreEsperimenti
from promptshield.esperimenti.rivalutazione import Rivalutazioni
from promptshield.moduli import importa_dai_moduli
from promptshield.ollama import ClientOllama
from promptshield.rete.limitatore import LimitatoreFrequenza
from promptshield.rete.validatore_indirizzi import ValidatoreIndirizzi

registro = logging.getLogger(__name__)


async def _esegui_avvii(app: FastAPI) -> None:
    """Chiama `all_avvio(app)` di ogni modulo che ha un `avvio.py`."""
    try:
        for modulo in importa_dai_moduli("avvio"):
            await modulo.all_avvio(app)
    except OperationalError:
        # La pagina dello stato deve poter dire che la base dati non risponde
        registro.error("Avvio incompleto: la base dati non risponde. Riavvia quando è disponibile.")


def crea_app(configurazione: Configurazione | None = None) -> FastAPI:
    configurazione = configurazione or leggi_configurazione()
    importa_dai_moduli("modelli")

    @asynccontextmanager
    async def ciclo_di_vita(app: FastAPI) -> AsyncIterator[None]:
        app.state.cifratura = crea_cifratura(configurazione)
        motore = crea_motore(configurazione.database_url)
        app.state.configurazione = configurazione
        app.state.sessioni = async_sessionmaker(motore, expire_on_commit=False)
        app.state.ollama = ClientOllama(configurazione.ollama_url)
        app.state.limitatore = LimitatoreFrequenza()
        app.state.compiti = []
        app.state.motore = MotoreCampagne(
            app.state.sessioni,
            app.state.cifratura,
            ValidatoreIndirizzi(configurazione.chatbot_dimostrativo_url),
            app.state.limitatore,
            app.state.ollama,
            configurazione.modello_giudice,
        )
        app.state.rivalutazioni = Rivalutazioni(app.state.sessioni, app.state.ollama)
        app.state.esperimenti = EsecutoreEsperimenti(
            app.state.sessioni,
            app.state.motore,
            ClientChatbotDimostrativo(configurazione.chatbot_dimostrativo_url),
        )
        try:
            await _esegui_avvii(app)
            yield
        finally:
            await app.state.esperimenti.chiudi()
            for compito in app.state.compiti:
                compito.cancel()
            await asyncio.gather(*app.state.compiti, return_exceptions=True)
            await app.state.motore.chiudi()
            await app.state.rivalutazioni.chiudi()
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
