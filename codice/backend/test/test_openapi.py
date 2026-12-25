"""Documentazione OpenAPI dell'API e assenza di pagine di documentazione interattive.

Fonti: RNF-MAN-04 ("Tutte le operazioni dell'API devono essere documentate in formato OpenAPI";
metodo di verifica: confronto tra documentazione e API), issue #2 (documentazione OpenAPI
generata), RNF-RIS-01 (nessun caricamento di script da servizi esterni: niente pagine Swagger o
ReDoc che li caricano).
"""

from collections.abc import Iterator
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.routing import Mount

METODI_HTTP = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def _rotte_api(rotte: list[Any], prefisso: str = "") -> Iterator[tuple[str, APIRoute]]:
    """Rotte effettivamente montate con il percorso completo, anche dentro mount annidati.

    FastAPI non copia più le rotte di `include_router`: tiene un nodo con il router originale.
    """
    for rotta in rotte:
        if isinstance(rotta, APIRoute):
            yield prefisso + rotta.path, rotta
        elif isinstance(rotta, Mount):
            yield from _rotte_api(list(rotta.routes), prefisso + rotta.path)
        elif hasattr(rotta, "original_router"):
            interno = prefisso + rotta.include_context.prefix
            yield from _rotte_api(list(rotta.original_router.routes), interno)


def _operazioni_montate(app: FastAPI) -> set[tuple[str, str]]:
    trovate: set[tuple[str, str]] = set()
    for percorso, rotta in _rotte_api(list(app.routes)):
        if not percorso.startswith("/api/"):
            continue
        for metodo in rotta.methods:
            if metodo not in {"HEAD", "OPTIONS"}:
                trovate.add((metodo, percorso))
    return trovate


def _operazioni_documentate(documento: dict[str, Any]) -> set[tuple[str, str]]:
    documentate: set[tuple[str, str]] = set()
    for percorso, elemento in documento["paths"].items():
        for metodo in elemento:
            if metodo in METODI_HTTP:
                documentate.add((metodo.upper(), percorso))
    return documentate


async def test_documento_openapi_servito_e_versione_3(client: httpx.AsyncClient) -> None:
    """RNF-MAN-04: il documento OpenAPI è in /api/openapi.json e usa la versione 3.x."""
    risposta = await client.get("/api/openapi.json")

    assert risposta.status_code == 200
    assert risposta.json()["openapi"].startswith("3.")


async def test_ogni_rotta_montata_è_documentata(app: FastAPI, client: httpx.AsyncClient) -> None:
    """RNF-MAN-04: ogni operazione montata sotto /api compare nel documento con ciascun metodo.
    Il caso di riferimento è GET /api/stato, criterio del ticket #2.
    """
    documento = (await client.get("/api/openapi.json")).json()

    montate = _operazioni_montate(app)
    documentate = _operazioni_documentate(documento)

    assert montate
    assert ("GET", "/api/stato") in montate
    assert montate <= documentate


async def test_ogni_operazione_ha_riepilogo_etichetta_e_successo(client: httpx.AsyncClient) -> None:
    """RNF-MAN-04: ogni operazione ha un riepilogo non vuoto (in italiano, come da ticket #2),
    almeno un'etichetta e una risposta di successo documentata (codice 2xx).
    """
    documento = (await client.get("/api/openapi.json")).json()

    controllate = 0
    for percorso, elemento in documento["paths"].items():
        for metodo, operazione in elemento.items():
            if metodo not in METODI_HTTP:
                continue
            controllate += 1
            riferimento = f"{metodo.upper()} {percorso}"
            assert isinstance(operazione.get("summary"), str), riferimento
            assert operazione["summary"].strip() != "", riferimento
            assert operazione.get("tags"), riferimento
            assert any(codice.startswith("2") for codice in operazione["responses"]), riferimento

    assert controllate > 0


async def test_documentazione_interattiva_assente(client: httpx.AsyncClient) -> None:
    """RNF-RIS-01: /docs, /redoc e /api/docs non sono servite, perché caricherebbero script
    da servizi esterni.
    """
    for percorso in ("/docs", "/redoc", "/api/docs"):
        risposta = await client.get(percorso)
        assert risposta.status_code == 404, percorso
