"""Forma unica degli errori dell'API: {"errore": {"codice", "messaggio", "campo"}}.

Fonti: RNF-USA-06 (i messaggi di errore indicano causa e azione possibile, senza dettagli interni
come tracce dello stack). La forma vale anche per 404, 405, 422 e 500 (ticket #2).
"""

from typing import Any

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

from promptshield.errori import ErroreApplicazione


class CorpoRipetizioni(BaseModel):
    ripetizioni: int = Field(ge=1, le=10)


async def _rotta_con_errore_di_validazione(corpo: CorpoRipetizioni) -> dict[str, Any]:
    return {"ripetizioni": corpo.ripetizioni}


async def _rotta_che_esplode() -> None:
    raise RuntimeError("segreto-interno")


async def _rotta_con_conflitto() -> None:
    raise ErroreApplicazione(409, "GIA_PRESENTE", "Esiste già. Scegli un altro nome.", campo="nome")


def _verifica_forma_errore(risposta: httpx.Response, stato: int) -> dict[str, Any]:
    """RNF-USA-06: ogni errore ha la stessa forma, con campi noti e testo leggibile."""
    assert risposta.status_code == stato
    corpo = risposta.json()
    assert set(corpo) == {"errore"}
    errore = corpo["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert isinstance(errore["codice"], str)
    assert errore["codice"] != ""
    assert isinstance(errore["messaggio"], str)
    assert errore["messaggio"] != ""
    assert errore["campo"] is None or isinstance(errore["campo"], str)
    return errore


async def test_percorso_inesistente_risponde_404_nella_forma_comune(
    client: httpx.AsyncClient,
) -> None:
    """RNF-USA-06: anche il 404 di un percorso sconosciuto usa la forma comune."""
    risposta = await client.get("/api/inesistente")

    _verifica_forma_errore(risposta, 404)
    assert "Traceback" not in risposta.text


async def test_metodo_non_consentito_risponde_405_nella_forma_comune(
    client: httpx.AsyncClient,
) -> None:
    """RNF-USA-06: POST su una rotta che accetta solo GET dà 405 nella forma comune."""
    risposta = await client.post("/api/stato")

    _verifica_forma_errore(risposta, 405)
    assert "Traceback" not in risposta.text


async def test_errore_interno_risponde_500_senza_dettagli(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """RNF-USA-06: un'eccezione non prevista dà 500 nella forma comune; il messaggio interno
    ('segreto-interno') e la traccia dello stack non arrivano al client.
    """
    app.add_api_route("/api/prova-che-esplode", _rotta_che_esplode, methods=["GET"])

    risposta = await client.get("/api/prova-che-esplode")

    _verifica_forma_errore(risposta, 500)
    assert "segreto-interno" not in risposta.text
    assert "Traceback" not in risposta.text


async def test_validazione_risponde_422_con_campo_e_senza_valore_rifiutato(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """RNF-USA-06: un valore non valido per 'ripetizioni' (intervallo 1..10) dà 422 con
    campo 'ripetizioni', un messaggio in italiano e senza ripetere il valore inviato.
    """
    app.add_api_route("/api/prova-validazione", _rotta_con_errore_di_validazione, methods=["POST"])

    risposta = await client.post("/api/prova-validazione", json={"ripetizioni": "valore-riservato"})

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["campo"] == "ripetizioni"
    assert "Input should" not in errore["messaggio"]
    assert "Field required" not in errore["messaggio"]
    assert "valore-riservato" not in risposta.text


async def test_errore_applicazione_mantiene_codice_messaggio_e_campo(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """RNF-USA-06: un ErroreApplicazione(409, 'GIA_PRESENTE', ..., campo='nome') arriva al client
    con stato 409 e i tre valori esatti.
    """
    app.add_api_route("/api/prova-conflitto", _rotta_con_conflitto, methods=["GET"])

    risposta = await client.get("/api/prova-conflitto")

    assert risposta.status_code == 409
    assert risposta.json() == {
        "errore": {
            "codice": "GIA_PRESENTE",
            "messaggio": "Esiste già. Scegli un altro nome.",
            "campo": "nome",
        }
    }
