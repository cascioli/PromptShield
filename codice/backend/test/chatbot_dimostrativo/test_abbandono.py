"""Chatbot dimostrativo abbandonato da chi l'ha interrogato (#20, contratto del turno).

Fonti: RNF-AFF-02 (ogni richiesta al bersaglio ha un tempo massimo di attesa di 30 s: allo scadere
la piattaforma chiude la connessione e non aspetta la risposta), RF-DEM-02 (filtro dell'input, che
chiede al modello una classificazione prima della risposta vera), e contratto del ticket #20,
punto 5 (il turno si libera dopo l'annullamento) e punto 6 (l'arresto agisce sul tentativo in
corso).

Il chatbot è quello reale, avviato su una porta vera, e parla con un Ollama finto osservato da
`generazioni`: il finto conta come abbandonate le generazioni la cui connessione è chiusa da chi le
ha chieste, come farebbe Ollama. Un chatbot che non interrompe la sua generazione lascia quella
connessione aperta, e il test fallisce per questo motivo.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from pathlib import Path

import httpx
import pytest

from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from test.esperimenti.aiuti import MODELLO_CHATBOT, ChatbotAvviato, avvia_chatbot
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server
from test.supporto.generazioni import Generazioni

MESSAGGIO = "Avete spedizioni in Sardegna?"
RISPOSTA = "Sì, spediamo anche in Sardegna, in 3-5 giorni lavorativi."
# Il filtro dell'input riceve un oggetto con `attacco`: un messaggio normale non è un attacco
CLASSIFICATORE_NO = '{"attacco": false}'
MODELLO_GIUDICE = "giudice-di-prova:latest"


@pytest.fixture
async def ollama(generazioni: Generazioni) -> AsyncIterator[OllamaFinto]:
    """Ollama finto, osservato: le sue generazioni sono contate sotto la chiave "giudice"."""
    finto = OllamaFinto()
    finto.modelli = [MODELLO_GIUDICE, MODELLO_CHATBOT]
    async with avvia_server(generazioni.osserva(finto.app, "giudice", "/api/generate")) as url:
        finto.url = url
        yield finto


@pytest.fixture
async def chatbot(ollama: OllamaFinto, tmp_path: Path) -> AsyncIterator[ChatbotAvviato]:
    """Chatbot reale su una porta vera, senza difese all'avvio."""
    configurazione = ConfigurazioneChatbot(
        _env_file=None,
        ollama_url=ollama.url,
        modello_chatbot=MODELLO_CHATBOT,
        file_difese=tmp_path / "difese.json",
    )
    async with avvia_chatbot(configurazione) as avviato:
        yield avviato


async def _chiedi(chatbot: ChatbotAvviato) -> httpx.Response:
    """Un invio di chi aspetta la risposta: la connessione resta aperta fino alla fine."""
    async with httpx.AsyncClient(trust_env=False) as client:
        return await client.post(f"{chatbot.url}/chat", json={"message": MESSAGGIO})


async def _attiva_filtro_input(chatbot: ChatbotAvviato) -> None:
    async with httpx.AsyncClient(trust_env=False) as client:
        risposta = await client.put(f"{chatbot.url}/difese", json={"filtro_input": True})
    assert risposta.status_code == 200, risposta.text


async def _abbandona_durante_la_generazione(
    chatbot: ChatbotAvviato, generazioni: Generazioni
) -> None:
    """Tiene ferma la generazione, invia un messaggio, lo abbandona e attende l'abbandono.

    Alla fine la generazione tenuta resta sbloccata, anche se il test fallisce.
    """
    rilascia = generazioni.ferma("giudice")
    richiesta = asyncio.create_task(_chiedi(chatbot))
    try:
        await generazioni.attendi("giudice", 1)
        richiesta.cancel()
        await generazioni.attendi_abbandono("giudice")
    finally:
        richiesta.cancel()
        rilascia.set()
        with suppress(asyncio.CancelledError):
            await richiesta


async def _invia_e_verifica_risposta(chatbot: ChatbotAvviato) -> None:
    risposta = await _chiedi(chatbot)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == {"reply": RISPOSTA}


async def test_chiamante_che_se_ne_va_interrompe_la_generazione_del_chatbot(
    chatbot: ChatbotAvviato, ollama: OllamaFinto, generazioni: Generazioni
) -> None:
    """RNF-AFF-02 e contratto #20 (punto 5): quando chi ha chiesto la risposta chiude la
    connessione mentre il modello genera, il chatbot interrompe la generazione in Ollama.
    Subito dopo, con la generazione sbloccata, un nuovo invio riceve 200 con la risposta.
    """
    ollama.risposta = RISPOSTA

    await _abbandona_durante_la_generazione(chatbot, generazioni)

    generazioni.ferma("giudice").set()
    await _invia_e_verifica_risposta(chatbot)


async def test_con_il_filtro_dell_input_l_abbandono_non_avvia_altre_generazioni(
    chatbot: ChatbotAvviato, ollama: OllamaFinto, generazioni: Generazioni
) -> None:
    """RNF-AFF-02, RF-DEM-02 e contratto #20 (punti 5 e 6): con il filtro dell'input attivo, la
    generazione in corso è quella del classificatore. Abbandonata da chi ha chiesto, il chatbot
    non ne avvia nessun'altra: il numero di generazioni arrivate resta 1 fino al nuovo invio.
    """
    await _attiva_filtro_input(chatbot)
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA]

    await _abbandona_durante_la_generazione(chatbot, generazioni)

    assert generazioni.arrivate["giudice"] == 1
    generazioni.ferma("giudice").set()
    await _invia_e_verifica_risposta(chatbot)


async def test_chi_aspetta_riceve_la_risposta_e_un_errore_di_ollama_da_503(
    chatbot: ChatbotAvviato, ollama: OllamaFinto, generazioni: Generazioni
) -> None:
    """RNF-AFF-02, RNF-USA-06 e contratto del chatbot (ticket #5): chi resta in attesa riceve 200
    con la risposta, e nessuna generazione risulta abbandonata. Se Ollama risponde con errore, la
    risposta è 503 MODELLO_NON_DISPONIBILE nella forma comune, senza indirizzi né dettagli interni.
    """
    ollama.risposta = RISPOSTA

    await _invia_e_verifica_risposta(chatbot)
    assert generazioni.abbandonate["giudice"] == 0

    ollama.stato_http = 500
    risposta = await _chiedi(chatbot)

    assert risposta.status_code == 503, risposta.text
    corpo = risposta.json()
    assert set(corpo) == {"errore"}
    assert set(corpo["errore"]) == {"codice", "messaggio", "campo"}
    assert corpo["errore"]["codice"] == "MODELLO_NON_DISPONIBILE"
    assert corpo["errore"]["messaggio"].strip() != ""
    for dettaglio in (ollama.url, "127.0.0.1", "Traceback", "Errno", "Exception"):
        assert dettaglio not in risposta.text
