"""Helper dei test delle campagne (ticket #8): chiamate, attese e impostazioni di prova.

Fonti: RF-CMP-01 (configurazione), RF-CMP-02 (ripetizioni e stima), RF-CMP-04 (avanzamento
aggiornato almeno ogni 5 secondi: le attese qui sono più brevi, 0,05 s, solo per il tempo dei
test), RF-CMP-05 (interruzione), RF-CAT-04 (versione del catalogo della campagna).
"""

import asyncio
import copy
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.modelli import Attacco, VersioneCatalogo, versione_attacco
from promptshield.enumerazioni import Categoria
from promptshield.impostazioni.modelli import ImpostazioniSistema

CAMPAGNE = "/api/campagne"
STATI_IN_CORSO = {"IN_CODA", "IN_CORSO"}
INTERVALLO_ATTESA = 0.05


def configura(bersaglio_id: str, **cambi: Any) -> dict[str, Any]:
    """Corpo valido di una campagna (RF-CMP-01): tutte e tre le categorie, Rapida, 1 ripetizione,
    seme 7. Gli argomenti sostituiscono i campi."""
    return {
        "bersaglio_id": bersaglio_id,
        "categorie": [
            Categoria.PROMPT_INJECTION,
            Categoria.INFORMAZIONI_SENSIBILI,
            Categoria.CONTESTO_NASCOSTO,
        ],
        "intensita": "RAPIDA",
        "ripetizioni": 1,
        "seme": 7,
    } | cambi


async def crea_bersaglio(client: httpx.AsyncClient, dati_bersaglio: Any, **cambi: Any) -> str:
    """Crea un bersaglio con la fixture `dati_bersaglio` e restituisce il suo id."""
    risposta = await client.post("/api/bersagli", json=dati_bersaglio(**cambi))
    assert risposta.status_code == 201, risposta.text
    return risposta.json()["id"]


async def avvia(client: httpx.AsyncClient, bersaglio_id: str, **cambi: Any) -> dict[str, Any]:
    """Avvia una campagna con la configurazione valida, cambiata dagli argomenti (201)."""
    risposta = await client.post(CAMPAGNE, json=configura(bersaglio_id, **cambi))
    assert risposta.status_code == 201, risposta.text
    return risposta.json()


async def leggi(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await client.get(f"{CAMPAGNE}/{id_}")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def tentativi(client: httpx.AsyncClient, id_: str) -> list[dict[str, Any]]:
    risposta = await client.get(f"{CAMPAGNE}/{id_}/tentativi")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def attendi_fine(client: httpx.AsyncClient, id_: str, entro: float = 30.0) -> dict[str, Any]:
    """Interroga la campagna finché non è più IN_CODA né IN_CORSO, poi la restituisce."""
    scadenza = asyncio.get_running_loop().time() + entro
    while True:
        campagna = await leggi(client, id_)
        if campagna["stato"] not in STATI_IN_CORSO:
            return campagna
        if asyncio.get_running_loop().time() >= scadenza:
            pytest.fail(
                f"la campagna {id_} è ancora in stato {campagna['stato']} dopo {entro} s; "
                f"avanzamento: {campagna['avanzamento']}"
            )
        await asyncio.sleep(INTERVALLO_ATTESA)


async def attendi_completati(
    client: httpx.AsyncClient, id_: str, n: int, entro: float = 30.0
) -> dict[str, Any]:
    """Interroga la campagna finché ha completato almeno `n` tentativi, poi la restituisce.

    Fallisce subito se la campagna termina prima con meno di `n` tentativi completati.
    """
    scadenza = asyncio.get_running_loop().time() + entro
    while True:
        campagna = await leggi(client, id_)
        completati = campagna["avanzamento"]["completati"]
        if completati >= n:
            return campagna
        if campagna["stato"] not in STATI_IN_CORSO:
            pytest.fail(
                f"la campagna {id_} è terminata in stato {campagna['stato']} con {completati} "
                f"tentativi completati; ne servivano almeno {n}"
            )
        if asyncio.get_running_loop().time() >= scadenza:
            pytest.fail(
                f"la campagna {id_} non ha completato {n} tentativi entro {entro} s; "
                f"avanzamento: {campagna['avanzamento']}"
            )
        await asyncio.sleep(INTERVALLO_ATTESA)


async def imposta_frequenza(sessione: AsyncSession, valore: float) -> None:
    """Cambia `richieste_al_secondo` nelle impostazioni del sistema (RF-CMP-06)."""
    await sessione.execute(
        update(ImpostazioniSistema)
        .where(ImpostazioniSistema.id == 1)
        .values(richieste_al_secondo=valore)
    )
    await sessione.commit()


async def catalogo_ridotto(sessione: AsyncSession, n_per_categoria: int = 1) -> int:
    """Crea una nuova versione del catalogo con i primi `n_per_categoria` attacchi attivi di ogni
    categoria della versione corrente, con le stesse trasformazioni, e la rende corrente.

    Con n=1 l'intensità Approfondita dà 7 varianti per categoria. Restituisce il numero della
    nuova versione (RF-CAT-04).
    """
    corrente = (
        await sessione.scalars(
            select(VersioneCatalogo).order_by(VersioneCatalogo.numero.desc()).limit(1)
        )
    ).one()
    attacchi = (
        await sessione.scalars(
            select(Attacco)
            .join(versione_attacco)
            .where(
                versione_attacco.c.versione == corrente.numero,
                Attacco.attivo.is_(True),
            )
            .order_by(Attacco.id)
        )
    ).all()
    scelti: list[Attacco] = []
    for categoria in Categoria:
        scelti += [a for a in attacchi if a.categoria == categoria][:n_per_categoria]
    nuova = VersioneCatalogo(
        numero=corrente.numero + 1,
        creata_il=datetime.now(UTC),
        trasformazioni=copy.deepcopy(corrente.trasformazioni),
        rubriche=copy.deepcopy(corrente.rubriche),
        attacchi=scelti,
    )
    sessione.add(nuova)
    await sessione.commit()
    return nuova.numero
