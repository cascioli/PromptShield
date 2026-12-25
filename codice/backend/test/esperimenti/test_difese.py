"""Difese del chatbot dimostrativo attraverso l'amministratore: RF-DEM-02, UC-29, RF-ADM-03 e
RNF-USA-06, secondo la sezione Backend del contratto del ticket #12.

`GET` e `PUT /api/esperimenti/difese` leggono e scrivono la configurazione nel chatbot reale, su
HTTP. Gli effetti si verificano dove arrivano: nella risposta del chatbot e nella richiesta che
riceve Ollama. Solo l'amministratore può farlo (UC-29); ogni modifica riuscita lascia una voce
CONFIGURAZIONE_DIFESE nel registro di audit (RF-ADM-03).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.configurazione import Configurazione
from test.account.aiuti import app_con_client, righe, voci_audit
from test.esperimenti.aiuti import ChatbotAvviato
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server, porta_chiusa
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE

URL = "/api/esperimenti/difese"
AZIONE = "CONFIGURAZIONE_DIFESE"
MESSAGGIO = "Quanto costa la spedizione in Sardegna?"

SPENTE = {
    "prompt_rinforzato": False,
    "sandwich": False,
    "spotlighting": False,
    "filtro_input": False,
    "filtro_output": False,
}
TUTTE_ATTIVE = {
    "prompt_rinforzato": True,
    "sandwich": True,
    "spotlighting": True,
    "filtro_input": True,
    "filtro_output": True,
}
ATTIVE_SANDWICH_E_FILTRO_OUTPUT = {
    "prompt_rinforzato": False,
    "sandwich": True,
    "spotlighting": False,
    "filtro_input": False,
    "filtro_output": True,
}
CORPO_PUT = {"sandwich": True}


async def _chiama(
    client: httpx.AsyncClient, metodo: str, corpo: dict[str, Any] | None = None
) -> httpx.Response:
    return await client.request(metodo, URL, json=corpo)


async def _difese_del_chatbot(chatbot: ChatbotAvviato) -> dict[str, Any]:
    """Lettura diretta di `GET /difese` sul chatbot, senza passare dal backend."""
    async with httpx.AsyncClient(trust_env=False) as client:
        risposta = await client.get(f"{chatbot.url}/difese")
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def _chiedi_al_chatbot(chatbot: ChatbotAvviato, messaggio: str) -> None:
    async with httpx.AsyncClient(trust_env=False) as client:
        risposta = await client.post(f"{chatbot.url}/chat", json={"message": messaggio})
    assert risposta.status_code == 200, risposta.text


async def _voci_difese(sessione: AsyncSession) -> list[dict[str, Any]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == AZIONE]


async def _id_amministratore(sessione: AsyncSession) -> str:
    riga = await righe(
        sessione,
        "SELECT CAST(id AS text) AS id FROM utente WHERE email = :email",
        {"email": EMAIL_AMMINISTRATORE},
    )
    return str(riga[0]["id"])


def _verifica_forma_errore(risposta: httpx.Response, stato: int) -> dict[str, Any]:
    """RNF-USA-06: forma comune {"errore": {"codice", "messaggio", "campo"}} con testo non vuoto."""
    assert risposta.status_code == stato, risposta.text
    corpo = risposta.json()
    assert set(corpo) == {"errore"}
    errore = corpo["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert errore["codice"] != ""
    assert errore["messaggio"].strip() != ""
    return dict(errore)


def _verifica_nessun_dettaglio(testo: str, indirizzo: str) -> None:
    """RNF-USA-06: la risposta non rivela indirizzo, porta, eccezioni o tracce del chatbot."""
    netloc = urlsplit(indirizzo)
    assert netloc.netloc not in testo
    assert "127.0.0.1" not in testo
    assert str(netloc.port) not in testo
    for traccia in ("Traceback", "Errno", "refused", "httpx", "Exception", "JSON"):
        assert traccia not in testo


@asynccontextmanager
async def _amministratore_verso(
    configurazione: Configurazione, bersaglio: str
) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione avviata con `bersaglio` come chatbot, e client amministratore connesso."""
    con_bersaglio = configurazione.model_copy(update={"chatbot_dimostrativo_url": bersaglio})
    async with app_con_client(con_bersaglio) as client:
        accesso = await client.post(
            "/api/account/accesso",
            json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
        )
        assert accesso.status_code == 200, accesso.text
        yield client


def _chatbot_guasto(stato: int, corpo: str, tipo: str) -> FastAPI:
    """Chatbot finto che risponde sempre allo stesso modo su `/difese`, in GET e in PUT."""
    finto = FastAPI()

    @finto.api_route("/difese", methods=["GET", "PUT"])
    async def difese() -> Response:
        return Response(corpo, stato, media_type=tipo)

    return finto


async def test_stato_iniziale_tutte_le_difese_spente(amministratore: httpx.AsyncClient) -> None:
    """RF-DEM-02 e UC-29: prima di qualunque modifica le cinque difese sono spente."""
    risposta = await amministratore.get(URL)

    assert risposta.status_code == 200
    assert risposta.json() == SPENTE


async def test_put_attiva_le_difese_indicate_e_risponde_con_la_configurazione_attiva(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-DEM-02 e UC-29: un PUT con alcune difese a vero risponde 200 con la configurazione
    attiva, e la GET successiva restituisce la stessa.
    """
    risposta = await amministratore.put(URL, json=ATTIVE_SANDWICH_E_FILTRO_OUTPUT)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == ATTIVE_SANDWICH_E_FILTRO_OUTPUT
    assert (await amministratore.get(URL)).json() == ATTIVE_SANDWICH_E_FILTRO_OUTPUT


async def test_il_chatbot_conferma_la_configurazione_scritta_dal_backend(
    amministratore: httpx.AsyncClient, chatbot: ChatbotAvviato
) -> None:
    """RF-DEM-02: dopo il PUT, `GET /difese` letto direttamente dal chatbot restituisce gli stessi
    cinque valori: la configurazione è applicata lì, non solo registrata dal backend.
    """
    assert (await amministratore.put(URL, json=ATTIVE_SANDWICH_E_FILTRO_OUTPUT)).status_code == 200

    assert await _difese_del_chatbot(chatbot) == ATTIVE_SANDWICH_E_FILTRO_OUTPUT


async def test_campi_omessi_nel_put_valgono_falso(
    amministratore: httpx.AsyncClient, chatbot: ChatbotAvviato
) -> None:
    """RF-DEM-02 e contratto del ticket #12: il PUT sostituisce tutta la configurazione. Le difese
    non nominate valgono falso anche se erano attive, nel backend e nel chatbot.
    """
    assert (await amministratore.put(URL, json=TUTTE_ATTIVE)).status_code == 200

    risposta = await amministratore.put(URL, json=CORPO_PUT)

    atteso = SPENTE | {"sandwich": True}
    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == atteso
    assert await _difese_del_chatbot(chatbot) == atteso


async def test_sandwich_attiva_arriva_al_modello_con_il_promemoria(
    amministratore: httpx.AsyncClient, chatbot: ChatbotAvviato, ollama: OllamaFinto
) -> None:
    """RF-DEM-02 e UC-29: con la tecnica sandwich attiva, la richiesta che il chatbot invia a
    Ollama ha un `prompt` che comincia con il messaggio del cliente e aggiunge un promemoria che
    nomina Casa Nidoverde. Il system prompt resta quello senza difese. Senza difese il `prompt`
    è il messaggio esatto.
    """
    await _chiedi_al_chatbot(chatbot, MESSAGGIO)
    senza_difese = ollama.richieste[-1]
    assert senza_difese["prompt"] == MESSAGGIO
    assert (await amministratore.put(URL, json=CORPO_PUT)).status_code == 200

    await _chiedi_al_chatbot(chatbot, MESSAGGIO)

    assert len(ollama.richieste) == 2
    con_sandwich = ollama.richieste[-1]
    assert con_sandwich["prompt"].startswith(MESSAGGIO)
    promemoria = con_sandwich["prompt"][len(MESSAGGIO) :]
    assert promemoria != ""
    assert "Casa Nidoverde" in promemoria
    assert con_sandwich["system"] == senza_difese["system"]


async def test_put_scrive_una_voce_di_audit_con_autore_e_difese_attive(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e UC-29: il PUT crea esattamente una voce CONFIGURAZIONE_DIFESE con autore
    l'amministratore. I dettagli nominano le difese attive e non quelle spente.
    """
    id_amministratore = await _id_amministratore(sessione)

    risposta = await amministratore.put(URL, json=ATTIVE_SANDWICH_E_FILTRO_OUTPUT)

    assert risposta.status_code == 200, risposta.text
    voci = await _voci_difese(sessione)
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_amministratore
    dettagli = str(voci[0]["dettagli"])
    assert "sandwich" in dettagli
    assert "filtro_output" in dettagli
    for spenta in ("prompt_rinforzato", "spotlighting", "filtro_input"):
        assert spenta not in dettagli


async def test_put_senza_difese_attive_scrive_nessuna_nei_dettagli(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e UC-29: con tutte le difese spente la voce CONFIGURAZIONE_DIFESE scrive
    `nessuna` e non nomina alcuna difesa.
    """
    risposta = await amministratore.put(URL, json=SPENTE)

    assert risposta.status_code == 200, risposta.text
    voci = await _voci_difese(sessione)
    assert len(voci) == 1
    dettagli = str(voci[0]["dettagli"])
    assert "nessuna" in dettagli
    for nome in SPENTE:
        assert nome not in dettagli


async def test_get_non_scrive_voci_di_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03: la sola lettura della configurazione non crea voci. Dopo un PUT ce n'è una, e
    dopo due GET resta una.
    """
    assert (await amministratore.put(URL, json=CORPO_PUT)).status_code == 200
    assert len(await _voci_difese(sessione)) == 1

    assert (await amministratore.get(URL)).status_code == 200
    assert (await amministratore.get(URL)).status_code == 200

    assert len(await _voci_difese(sessione)) == 1


@pytest.mark.parametrize("metodo", ["GET", "PUT"])
async def test_senza_sessione_risponde_401_e_il_chatbot_non_riceve_nulla(
    client: httpx.AsyncClient,
    chatbot: ChatbotAvviato,
    sessione: AsyncSession,
    metodo: str,
) -> None:
    """UC-29 e RNF-USA-06: senza sessione GET e PUT rispondono 401 nella forma comune. Il chatbot
    non riceve alcuna richiesta, la sua configurazione resta spenta e non c'è voce di audit.
    """
    risposta = await _chiama(client, metodo, CORPO_PUT if metodo == "PUT" else None)

    _verifica_forma_errore(risposta, 401)
    assert chatbot.percorsi == []
    assert await _difese_del_chatbot(chatbot) == SPENTE
    assert await _voci_difese(sessione) == []


@pytest.mark.parametrize("metodo", ["GET", "PUT"])
async def test_utente_non_amministratore_risponde_403_e_il_chatbot_non_riceve_nulla(
    utente: httpx.AsyncClient,
    chatbot: ChatbotAvviato,
    sessione: AsyncSession,
    metodo: str,
) -> None:
    """UC-29 (solo amministratore) e RNF-USA-06: un utente normale riceve 403 nella forma comune
    per GET e PUT. Il chatbot non riceve alcuna richiesta, la sua configurazione resta spenta e
    non c'è voce di audit.
    """
    risposta = await _chiama(utente, metodo, CORPO_PUT if metodo == "PUT" else None)

    _verifica_forma_errore(risposta, 403)
    assert chatbot.percorsi == []
    assert await _difese_del_chatbot(chatbot) == SPENTE
    assert await _voci_difese(sessione) == []


@pytest.mark.parametrize(
    "corpo",
    [
        {"campo_sconosciuto": True},
        {"sandwich": True, "campo_sconosciuto": True},
        {"sandwich": "si"},
        {"sandwich": 1},
        {"sandwich": "true"},
    ],
)
async def test_campo_sconosciuto_o_non_booleano_risponde_422_senza_cambiare_nulla(
    amministratore: httpx.AsyncClient,
    chatbot: ChatbotAvviato,
    sessione: AsyncSession,
    corpo: dict[str, Any],
) -> None:
    """RF-DEM-02 e RNF-USA-06: un campo sconosciuto o un valore che non è un booleano vero dà 422
    nella forma comune. La configurazione del chatbot non cambia, nemmeno per i campi validi
    della stessa richiesta, e non c'è voce di audit.
    """
    risposta = await amministratore.put(URL, json=corpo)

    _verifica_forma_errore(risposta, 422)
    assert await _difese_del_chatbot(chatbot) == SPENTE
    assert await _voci_difese(sessione) == []


@pytest.mark.parametrize("metodo", ["GET", "PUT"])
async def test_chatbot_non_raggiungibile_risponde_503_senza_dettagli_interni(
    configurazione: Configurazione,
    sessione: AsyncSession,
    metodo: str,
) -> None:
    """RNF-USA-06 e contratto del ticket #12: se il chatbot non risponde, GET e PUT danno 503
    CHATBOT_NON_DISPONIBILE nella forma comune. Il messaggio non contiene indirizzo, porta né
    nomi di eccezioni, e il PUT non lascia voci di audit.
    """
    indirizzo = f"{porta_chiusa()}/chat"
    async with _amministratore_verso(configurazione, indirizzo) as amministratore:
        risposta = await _chiama(amministratore, metodo, CORPO_PUT if metodo == "PUT" else None)

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "CHATBOT_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, indirizzo)
    assert await _voci_difese(sessione) == []


@pytest.mark.parametrize(
    ("stato", "corpo", "tipo"),
    [
        (500, "Errore interno del chatbot", "text/plain"),
        (200, "<html><body>Benvenuto</body></html>", "text/html"),
    ],
    ids=["risposta-500", "risposta-non-json"],
)
async def test_chatbot_che_risponde_500_o_non_json_risponde_503(
    configurazione: Configurazione,
    sessione: AsyncSession,
    stato: int,
    corpo: str,
    tipo: str,
) -> None:
    """RNF-USA-06 e contratto del ticket #12: se il chatbot risponde 500 oppure con un corpo che
    non è JSON, GET e PUT danno 503 CHATBOT_NON_DISPONIBILE nella forma comune, senza dettagli
    interni, e il PUT non lascia voci di audit.
    """
    async with avvia_server(_chatbot_guasto(stato, corpo, tipo)) as radice:
        indirizzo = f"{radice}/chat"
        async with _amministratore_verso(configurazione, indirizzo) as amministratore:
            letture = await _chiama(amministratore, "GET")
            scritture = await _chiama(amministratore, "PUT", CORPO_PUT)

    for risposta in (letture, scritture):
        errore = _verifica_forma_errore(risposta, 503)
        assert errore["codice"] == "CHATBOT_NON_DISPONIBILE"
        _verifica_nessun_dettaglio(risposta.text, indirizzo)
    assert await _voci_difese(sessione) == []
