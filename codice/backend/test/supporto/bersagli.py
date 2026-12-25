from collections.abc import AsyncIterator, Callable
from ipaddress import ip_address
from typing import Any

import pytest

from test.finti.bersaglio import BersaglioFinto
from test.finti.server import avvia_server


@pytest.fixture
async def bersaglio_finto() -> AsyncIterator[BersaglioFinto]:
    """Chatbot finto in ascolto su 127.0.0.1, configurato come chatbot dimostrativo: è l'unico
    indirizzo interno ammesso (RNF-SIC-06), quindi i test possono raggiungerlo."""
    finto = BersaglioFinto()
    async with avvia_server(finto.app) as url:
        finto.url = f"{url}/chat"
        yield finto


@pytest.fixture
def dati_bersaglio(bersaglio_finto: BersaglioFinto) -> Callable[..., dict[str, Any]]:
    """Corpo valido per creare o modificare un bersaglio; gli argomenti sostituiscono i campi."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return {
            "nome": "Negozio di prova",
            "url": bersaglio_finto.url,
            "modello_richiesta": '{"message": "{{prompt}}"}',
            "percorso_risposta": "reply",
            "dichiarazione": True,
        } | cambi

    return costruisci


def _e_un_indirizzo(host: str) -> bool:
    try:
        ip_address(host)
    except ValueError:
        return False
    return True


@pytest.fixture
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[list[str]]]:
    """DNS simulato: a ogni nome corrisponde la sequenza delle risposte, una per risoluzione;
    l'ultima si ripete. Un nome assente non si risolve, un indirizzo IP vale se stesso."""
    risposte: dict[str, list[list[str]]] = {}

    async def risolvi_nome(host: str, porta: int) -> list[str]:
        if host not in risposte and _e_un_indirizzo(host):
            return [host]
        if not risposte.get(host):
            raise OSError("nome non risolto")
        sequenza = risposte[host]
        return sequenza.pop(0) if len(sequenza) > 1 else sequenza[0]

    monkeypatch.setattr("promptshield.rete.dns.risolvi_nome", risolvi_nome)
    return risposte
