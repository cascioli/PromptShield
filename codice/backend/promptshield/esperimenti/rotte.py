from typing import Annotated

from fastapi import APIRouter, Depends

from promptshield.account.dipendenze import AmministratoreCorrente
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.dipendenze import ConfigurazioneCorrente, SessioneDB
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.servizio import ServizioEsperimenti

rotte = APIRouter(prefix="/esperimenti", tags=["Esperimenti"])


def _servizio(sessione: SessioneDB, configurazione: ConfigurazioneCorrente) -> ServizioEsperimenti:
    chatbot = ClientChatbotDimostrativo(configurazione.chatbot_dimostrativo_url)
    return ServizioEsperimenti(sessione, chatbot)


Servizio = Annotated[ServizioEsperimenti, Depends(_servizio)]


@rotte.get("/difese", summary="Difese attive sul chatbot dimostrativo")
async def difese(_: AmministratoreCorrente, servizio: Servizio) -> ConfigurazioneDifesa:
    return await servizio.difese()


@rotte.put("/difese", summary="Modifica delle difese attive sul chatbot dimostrativo")
async def configura_difese(
    corpo: ConfigurazioneDifesa, amministratore: AmministratoreCorrente, servizio: Servizio
) -> ConfigurazioneDifesa:
    return await servizio.configura_difese(amministratore, corpo)
