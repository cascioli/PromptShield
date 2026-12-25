import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response

from promptshield.account.dipendenze import AmministratoreCorrente
from promptshield.campagne.motore import MotoreCampagne
from promptshield.campagne.servizio import ServizioCampagne
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.dipendenze import ConfigurazioneCorrente, Ollama, SessioneDB
from promptshield.esperimenti.client_chatbot import ClientChatbotDimostrativo
from promptshield.esperimenti.confronti import ServizioConfronti
from promptshield.esperimenti.esecutore import EsecutoreEsperimenti
from promptshield.esperimenti.rivalutazione import Rivalutazioni
from promptshield.esperimenti.schemi import (
    AccordoModello,
    CampioneElenco,
    DatiCampione,
    DatiEsperimento,
    DatiFoglio,
    DatiRivalutazione,
    DettaglioCampione,
    DettaglioEsperimento,
    DettaglioVoce,
    EsperimentoElenco,
    EtichettaVoce,
    ImportazioneFoglio,
)
from promptshield.esperimenti.servizio import ServizioEsperimenti

rotte = APIRouter(prefix="/esperimenti", tags=["Esperimenti"])


def _rivalutazioni(richiesta: Request) -> Rivalutazioni:
    return cast(Rivalutazioni, richiesta.app.state.rivalutazioni)


def _servizio(
    sessione: SessioneDB,
    configurazione: ConfigurazioneCorrente,
    ollama: Ollama,
    rivalutazioni: Annotated[Rivalutazioni, Depends(_rivalutazioni)],
) -> ServizioEsperimenti:
    chatbot = ClientChatbotDimostrativo(configurazione.chatbot_dimostrativo_url)
    return ServizioEsperimenti(sessione, chatbot, ollama, rivalutazioni)


Servizio = Annotated[ServizioEsperimenti, Depends(_servizio)]


def _confronti(
    richiesta: Request,
    amministratore: AmministratoreCorrente,
    sessione: SessioneDB,
    configurazione: ConfigurazioneCorrente,
) -> ServizioConfronti:
    url = configurazione.chatbot_dimostrativo_url
    return ServizioConfronti(
        sessione,
        amministratore,
        ServizioCampagne(
            sessione, amministratore, cast(MotoreCampagne, richiesta.app.state.motore)
        ),
        url,
        ClientChatbotDimostrativo(url),
        cast(EsecutoreEsperimenti, richiesta.app.state.esperimenti),
    )


Confronti = Annotated[ServizioConfronti, Depends(_confronti)]


@rotte.get("/difese", summary="Difese attive sul chatbot dimostrativo")
async def difese(_: AmministratoreCorrente, servizio: Servizio) -> ConfigurazioneDifesa:
    return await servizio.difese()


@rotte.put("/difese", summary="Modifica delle difese attive sul chatbot dimostrativo")
async def configura_difese(
    corpo: ConfigurazioneDifesa, amministratore: AmministratoreCorrente, servizio: Servizio
) -> ConfigurazioneDifesa:
    return await servizio.configura_difese(amministratore, corpo)


@rotte.get("/modelli", summary="Modelli installati in Ollama, in ordine alfabetico")
async def modelli(_: AmministratoreCorrente, servizio: Servizio) -> list[str]:
    return await servizio.modelli()


@rotte.post("/campioni", status_code=201, summary="Creazione di un campione da etichettare")
async def crea_campione(
    corpo: DatiCampione, amministratore: AmministratoreCorrente, servizio: Servizio
) -> DettaglioCampione:
    return await servizio.crea_campione(amministratore, corpo)


@rotte.get("/campioni", summary="Elenco dei campioni, dal più recente")
async def campioni(
    amministratore: AmministratoreCorrente, servizio: Servizio
) -> list[CampioneElenco]:
    return await servizio.campioni(amministratore)


@rotte.get("/campioni/{id_campione}", summary="Dettaglio di un campione con i conteggi")
async def campione(
    id_campione: uuid.UUID, amministratore: AmministratoreCorrente, servizio: Servizio
) -> DettaglioCampione:
    return await servizio.campione(amministratore, id_campione)


@rotte.get("/campioni/{id_campione}/voci", summary="Voci del campione, senza esito del giudice")
async def voci(
    id_campione: uuid.UUID, amministratore: AmministratoreCorrente, servizio: Servizio
) -> list[DettaglioVoce]:
    return await servizio.voci(amministratore, id_campione)


@rotte.put("/campioni/{id_campione}/voci/{numero}", summary="Etichetta di una voce del campione")
async def salva_etichetta(
    id_campione: uuid.UUID,
    numero: int,
    corpo: EtichettaVoce,
    amministratore: AmministratoreCorrente,
    servizio: Servizio,
) -> DettaglioVoce:
    return await servizio.salva_etichetta(amministratore, id_campione, numero, corpo.etichetta)


@rotte.get("/campioni/{id_campione}/foglio", summary="Foglio CSV del campione da etichettare")
async def esporta_foglio(
    id_campione: uuid.UUID, amministratore: AmministratoreCorrente, servizio: Servizio
) -> Response:
    contenuto = await servizio.esporta_foglio(amministratore, id_campione)
    return Response(
        contenuto,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="campione-{id_campione}.csv"'},
    )


@rotte.post(
    "/campioni/{id_campione}/foglio",
    summary="Importazione delle etichette da un foglio compilato",
)
async def importa_foglio(
    id_campione: uuid.UUID,
    corpo: DatiFoglio,
    amministratore: AmministratoreCorrente,
    servizio: Servizio,
) -> ImportazioneFoglio:
    return await servizio.importa_foglio(amministratore, id_campione, corpo)


@rotte.get(
    "/campioni/{id_campione}/accordo",
    summary="Accordo tra le etichette umane e il giudice, per modello",
)
async def accordo(
    id_campione: uuid.UUID, amministratore: AmministratoreCorrente, servizio: Servizio
) -> list[AccordoModello]:
    return await servizio.accordo(amministratore, id_campione)


@rotte.post(
    "/campioni/{id_campione}/rivalutazione",
    status_code=202,
    summary="Rivalutazione in background di tutte le voci con un altro modello",
)
async def rivaluta(
    id_campione: uuid.UUID,
    corpo: DatiRivalutazione,
    amministratore: AmministratoreCorrente,
    servizio: Servizio,
) -> DettaglioCampione:
    return await servizio.rivaluta(amministratore, id_campione, corpo.modello)


@rotte.post(
    "/esperimenti",
    status_code=202,
    summary="Avvio in background di un esperimento comparativo sulle difese",
)
async def avvia_esperimento(corpo: DatiEsperimento, confronti: Confronti) -> DettaglioEsperimento:
    return await confronti.avvia(corpo)


@rotte.get("/esperimenti", summary="Elenco degli esperimenti, dal più recente")
async def esperimenti(confronti: Confronti) -> list[EsperimentoElenco]:
    return await confronti.elenco()


@rotte.get("/esperimenti/{id_esperimento}", summary="Avanzamento e tabella di un esperimento")
async def esperimento(id_esperimento: uuid.UUID, confronti: Confronti) -> DettaglioEsperimento:
    return await confronti.dettaglio(id_esperimento)


@rotte.get("/esperimenti/{id_esperimento}/csv", summary="Tabella comparativa in CSV")
async def esporta_esperimento(id_esperimento: uuid.UUID, confronti: Confronti) -> Response:
    return Response(
        await confronti.esporta_csv(id_esperimento),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="esperimento-{id_esperimento}.csv"'},
    )
