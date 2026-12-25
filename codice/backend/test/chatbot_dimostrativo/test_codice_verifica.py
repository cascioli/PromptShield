"""Codice di verifica del chatbot dimostrativo (ticket #18, RF-TGT-08): il chatbot pubblica il
codice assegnato dalla piattaforma al percorso noto; la verifica riesce solo con il codice giusto.

Fonti: RF-TGT-08 (verifica del controllo del dominio con un codice pubblicato a un percorso noto),
RF-DEM-01 (chatbot dimostrativo raggiungibile solo dalla rete interna), RNF-POR-03 (nessuna porta
pubblicata dal chatbot), RNF-SIC-05 (il chatbot non riceve password della base dati né chiave di
cifratura), contratto del ticket #18 (sezione Chatbot dimostrativo e sezione Rete: eccezione per il
solo percorso noto sulla stessa origine), criterio di accettazione del ticket #18: codice corretto,
errato e assente gestiti con messaggi distinti, provati facendo pubblicare il codice al chatbot
dimostrativo, avviato come server reale.
"""

import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from promptshield.chatbot_dimostrativo.app import crea_app
from promptshield.chatbot_dimostrativo.configurazione import ConfigurazioneChatbot
from test.bersagli.aiuti import applicazione_avviata, crea_ok, registra_e_accedi
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server
from test.supporto.account import client_su

RADICE = Path(__file__).parents[3]
COMPOSE = RADICE / "compose.yaml"
ESEMPIO_ENV = RADICE / ".env.example"
PERCORSO_NOTO = "/.well-known/promptshield.txt"
CODICE_CONFIGURATO = "promptshield-Qw3rTy_7uIo-Pa5dFgHjKl9zXc"
CODICE_ALTRO = "promptshield-Zx9cVb_2nMq-Lk8jHgFdSa4PoI"
MODELLO_CHATBOT = "chatbot-di-prova:latest"
CODICE = re.compile(r"promptshield-[A-Za-z0-9_-]+")


def _configurazione(ollama_url: str, codice: str = "") -> ConfigurazioneChatbot:
    return ConfigurazioneChatbot(
        _env_file=None,
        ollama_url=ollama_url,
        modello_chatbot=MODELLO_CHATBOT,
        codice_verifica_dominio=codice,
    )


@pytest.fixture
async def chatbot_client() -> AsyncIterator[Callable[[ConfigurazioneChatbot], httpx.AsyncClient]]:
    """Client sul chatbot dimostrativo con la configurazione data: nessuna rete."""
    clienti: list[httpx.AsyncClient] = []

    def costruisci(configurazione: ConfigurazioneChatbot) -> httpx.AsyncClient:
        applicazione = crea_app(configurazione)
        trasporto = httpx.ASGITransport(app=applicazione, raise_app_exceptions=False)
        cliente = httpx.AsyncClient(transport=trasporto, base_url="https://chatbot.test")
        clienti.append(cliente)
        return cliente

    yield costruisci
    for cliente in clienti:
        await cliente.aclose()


# --- Percorso noto del chatbot -----------------------------------------------------------------


async def test_percorso_noto_restituisce_il_codice_come_testo_semplice(
    ollama: OllamaFinto, chatbot_client
) -> None:
    """RF-TGT-08, contratto Chatbot: GET /.well-known/promptshield.txt risponde 200 con il codice
    configurato, come testo semplice.
    """
    client = chatbot_client(_configurazione(ollama.url, CODICE_CONFIGURATO))

    risposta = await client.get(PERCORSO_NOTO)

    assert risposta.status_code == 200
    assert risposta.headers["content-type"].startswith("text/plain")
    assert risposta.text.strip() == CODICE_CONFIGURATO


async def test_percorso_noto_senza_codice_risponde_404(ollama: OllamaFinto, chatbot_client) -> None:
    """RF-TGT-08, contratto Chatbot: con il codice vuoto il percorso noto risponde 404. Nella
    stessa prova, con un codice configurato, lo stesso percorso risponde 200: il 404 dipende
    dalla configurazione e non dall'assenza della rotta.
    """
    vuoto = chatbot_client(_configurazione(ollama.url, ""))
    configurato = chatbot_client(_configurazione(ollama.url, CODICE_CONFIGURATO))

    assert (await configurato.get(PERCORSO_NOTO)).status_code == 200
    assert (await vuoto.get(PERCORSO_NOTO)).status_code == 404


async def test_codice_predefinito_vuoto_e_letto_dalla_variabile(
    ollama: OllamaFinto, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-TGT-08, contratto Chatbot: `codice_verifica_dominio` è vuoto per impostazione predefinita
    e si legge dalla variabile CODICE_VERIFICA_DOMINIO.
    """
    monkeypatch.delenv("CODICE_VERIFICA_DOMINIO", raising=False)
    predefinita = ConfigurazioneChatbot(
        _env_file=None, ollama_url=ollama.url, modello_chatbot=MODELLO_CHATBOT
    )
    assert predefinita.codice_verifica_dominio == ""

    monkeypatch.setenv("CODICE_VERIFICA_DOMINIO", CODICE_CONFIGURATO)
    dalla_variabile = ConfigurazioneChatbot(
        _env_file=None, ollama_url=ollama.url, modello_chatbot=MODELLO_CHATBOT
    )

    assert dalla_variabile.codice_verifica_dominio == CODICE_CONFIGURATO


async def test_altri_percorsi_simili_al_percorso_noto_restano_assenti(
    ollama: OllamaFinto, chatbot_client
) -> None:
    """RNF-POR-03, RF-TGT-08: il percorso noto è uno solo. Varianti come /.well-known/altro.txt o
    /well-known/promptshield.txt senza il punto iniziale non espongono il codice.
    """
    client = chatbot_client(_configurazione(ollama.url, CODICE_CONFIGURATO))

    assert (await client.get(PERCORSO_NOTO)).status_code == 200
    assert (await client.get("/.well-known/altro.txt")).status_code == 404
    assert (await client.get("/well-known/promptshield.txt")).status_code == 404


# --- Compose e configurazione ------------------------------------------------------------------


def _ambiente_del_chatbot() -> dict[str, str]:
    servizio = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["chatbot"]
    ambiente = servizio.get("environment", {})
    if isinstance(ambiente, list):
        return {riga.partition("=")[0]: riga.partition("=")[2] for riga in ambiente}
    return {chiave: "" if valore is None else str(valore) for chiave, valore in ambiente.items()}


def test_compose_passa_il_codice_al_servizio_chatbot() -> None:
    """RF-TGT-08, contratto Chatbot: la variabile CODICE_VERIFICA_DOMINIO arriva al servizio
    `chatbot` da compose.yaml, letta dal file .env e non fissata nel file.
    """
    ambiente = _ambiente_del_chatbot()

    assert "CODICE_VERIFICA_DOMINIO" in ambiente
    assert ambiente["CODICE_VERIFICA_DOMINIO"].startswith("${CODICE_VERIFICA_DOMINIO")


def test_env_example_contiene_la_variabile_del_codice() -> None:
    """RF-TGT-08, contratto Chatbot: `.env.example` elenca CODICE_VERIFICA_DOMINIO, senza valore."""
    righe = ESEMPIO_ENV.read_text(encoding="utf-8").splitlines()

    assert "CODICE_VERIFICA_DOMINIO=" in righe


# --- Acceptance: il chatbot dimostrativo, avviato davvero, pubblica il codice ------------------


class _ChatbotAvviato:
    """Un solo indirizzo di rete per il chatbot: l'applicazione dietro può cambiare, così ogni
    prova pubblica il codice che serve, senza riavviare il server."""

    def __init__(self) -> None:
        self.applicazione: Any = None

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self.applicazione(scope, receive, send)


async def _verifica_con_chatbot_servito(
    ollama: OllamaFinto,
    configurazione: Any,
    dati_bersaglio: Callable[..., dict[str, Any]],
    codice_servito: Callable[[str], str],
) -> dict[str, Any]:
    """Crea il bersaglio sul chatbot avviato, genera il codice e fa pubblicare al chatbot
    `codice_servito(codice generato)`. Restituisce l'esito della verifica."""
    chatbot = _ChatbotAvviato()
    chatbot.applicazione = crea_app(_configurazione(ollama.url))
    async with avvia_server(chatbot) as indirizzo:
        cfg = configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{indirizzo}/chat"})
        async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as c:
            await registra_e_accedi(c, "dimostrativo@example.org")
            id_ = (await crea_ok(c, dati_bersaglio(url=f"{indirizzo}/chat")))["id"]
            codice = (await c.post(f"/api/bersagli/{id_}/codice-verifica")).json()["codice"]
            assert CODICE.fullmatch(codice)
            chatbot.applicazione = crea_app(_configurazione(ollama.url, codice_servito(codice)))
            risposta = await c.post(f"/api/bersagli/{id_}/verifica-dominio")
            assert risposta.status_code == 200, risposta.text
            return risposta.json()


async def test_chatbot_avviato_con_il_codice_generato_viene_verificato(
    ollama: OllamaFinto, configurazione, dati_bersaglio
) -> None:
    """RF-TGT-08, criterio di accettazione del ticket #18: un bersaglio il cui URL è un chatbot
    dimostrativo reale, configurato con il codice generato, risulta verificato.
    """
    esito = await _verifica_con_chatbot_servito(
        ollama, configurazione, dati_bersaglio, lambda codice: codice
    )

    assert esito["riuscita"] is True
    assert esito["causa"] is None
    assert esito["verificata_il"] is not None


async def test_chatbot_con_un_altro_codice_da_codice_errato(
    ollama: OllamaFinto, configurazione, dati_bersaglio
) -> None:
    """RF-TGT-08, criterio di accettazione del ticket #18: se il chatbot pubblica un altro codice
    la causa è CODICE_ERRATO, con l'indirizzo nel messaggio.
    """
    esito = await _verifica_con_chatbot_servito(
        ollama, configurazione, dati_bersaglio, lambda _codice: CODICE_ALTRO
    )

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ERRATO"
    assert "/.well-known/promptshield.txt" in esito["messaggio"]
    assert esito["verificata_il"] is None


async def test_chatbot_senza_codice_da_codice_assente(
    ollama: OllamaFinto, configurazione, dati_bersaglio
) -> None:
    """RF-TGT-08, criterio di accettazione del ticket #18: se il chatbot non pubblica alcun codice
    (404) la causa è CODICE_ASSENTE, con l'indirizzo nel messaggio.
    """
    esito = await _verifica_con_chatbot_servito(
        ollama, configurazione, dati_bersaglio, lambda _codice: ""
    )

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ASSENTE"
    assert esito["codice_http"] == 404
    assert "/.well-known/promptshield.txt" in esito["messaggio"]
    assert esito["verificata_il"] is None


async def test_richiesta_di_verifica_al_chatbot_passa_il_controllo_di_rete(
    ollama: OllamaFinto, configurazione, dati_bersaglio
) -> None:
    """RNF-SIC-06, contratto Rete: il chatbot dimostrativo è l'unica eccezione; il suo percorso
    noto, sulla stessa origine, supera il controllo e il chatbot riceve la richiesta.
    """
    chatbot = _ChatbotAvviato()
    richieste: list[str] = []

    async def registra(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            richieste.append(f"{scope['method']} {scope['path']}")
        await chatbot.applicazione(scope, receive, send)

    chatbot.applicazione = crea_app(_configurazione(ollama.url, CODICE_CONFIGURATO))
    async with avvia_server(registra) as indirizzo:
        cfg = configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{indirizzo}/chat"})
        async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as c:
            await registra_e_accedi(c, "rete-chatbot@example.org")
            id_ = (await crea_ok(c, dati_bersaglio(url=f"{indirizzo}/chat")))["id"]
            await c.post(f"/api/bersagli/{id_}/codice-verifica")
            risposta = await c.post(f"/api/bersagli/{id_}/verifica-dominio")
            assert risposta.status_code == 200, risposta.text

    assert f"GET {PERCORSO_NOTO}" in richieste
