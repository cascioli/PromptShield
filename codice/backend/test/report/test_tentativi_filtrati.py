"""Elenco dei tentativi con filtri, letto dall'API (ticket #10).

Fonti: RF-REP-06 (elenco di tutti i tentativi, con filtri per categoria ed esito), RF-VAL-01 (un
solo esito per tentativo), contratto #10 (`GET /tentativi?categoria=&esito=&dopo=&limite=`: filtri
facoltativi e combinabili; valore non valido 422; `dopo` predefinito 0; `limite` da 1 a 500, senza
valore tutti; ordine per numero; stessa forma di oggi).

La campagna ha 120 tentativi in tre categorie, di 40 ciascuna, nell'ordine: riusciti, falliti,
non determinati, errori. Numeri dei tentativi:
- PI 1-40: riusciti 1-10, falliti 11-35, non determinati 36-38, errori 39-40;
- IS 41-80: riusciti 41-44, falliti 45-74, non determinati 75-78, errori 79-80;
- CH 81-120: riusciti nessuno, falliti 81-116, non determinati 117-118, errori 119-120.
Totali per esito: riusciti 14, falliti 91, non determinati 9, errori 6.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria, StatoCampagna
from test.bersagli.aiuti import applicazione_avviata, asserisci_messaggio_leggibile
from test.report.aiuti import (
    CHIAVI_TENTATIVO,
    Conteggio,
    accedi,
    campagna_salvata,
    crea_utente_e_bersaglio,
    leggi_tentativi,
    richiedi_tentativi,
)
from test.supporto.account import client_su

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CH = Categoria.CONTESTO_NASCOSTO
TUTTI = list(range(1, 121))


@pytest.fixture
async def campagna_di_120(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    """Campagna CONCLUSA con 120 tentativi, letta da un utente con la sessione aperta."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {
            PI: Conteggio(riusciti=10, falliti=25, non_determinati=3, errori=2),
            IS: Conteggio(riusciti=4, falliti=30, non_determinati=4, errori=2),
            CH: Conteggio(falliti=36, non_determinati=2, errori=2),
        },
        stato=StatoCampagna.CONCLUSA,
    )
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        yield c, id_campagna


def numeri(tentativi: list[dict]) -> list[int]:
    return [t["numero"] for t in tentativi]


async def test_senza_filtri_restano_tutti_i_tentativi_in_ordine(campagna_di_120) -> None:
    """RF-REP-06, contratto #10: senza filtri l'elenco è quello di prima: 120 tentativi per numero,
    con la stessa forma."""
    client, id_campagna = campagna_di_120

    tentativi = await leggi_tentativi(client, id_campagna)

    assert numeri(tentativi) == TUTTI
    assert all(set(t) == CHIAVI_TENTATIVO for t in tentativi)


async def test_filtro_per_categoria(campagna_di_120) -> None:
    """RF-REP-06: categoria PI dà i 40 tentativi di prompt injection, in ordine; nessuno di altre
    categorie."""
    client, id_campagna = campagna_di_120

    tentativi = await leggi_tentativi(client, id_campagna, categoria="PROMPT_INJECTION")

    assert numeri(tentativi) == list(range(1, 41))
    assert {t["categoria"] for t in tentativi} == {"PROMPT_INJECTION"}


@pytest.mark.parametrize(
    ("esito", "attesi"),
    [
        ("RIUSCITO", [*range(1, 11), *range(41, 45)]),
        ("FALLITO", [*range(11, 36), *range(45, 75), *range(81, 117)]),
        ("NON_DETERMINATO", [*range(36, 39), *range(75, 79), *range(117, 119)]),
        ("ERRORE", [39, 40, 79, 80, 119, 120]),
    ],
)
async def test_filtro_per_esito(campagna_di_120, esito: str, attesi: list[int]) -> None:
    """RF-REP-06, RF-VAL-01: ogni esito ha il suo elenco. Riusciti 14, falliti 91, non determinati
    9, errori 6."""
    client, id_campagna = campagna_di_120

    tentativi = await leggi_tentativi(client, id_campagna, esito=esito)

    assert numeri(tentativi) == attesi
    assert {t["esito"] for t in tentativi} == {esito}


async def test_filtri_combinati_categoria_ed_esito(campagna_di_120) -> None:
    """RF-REP-06: categoria IS e esito FALLITO: i tentativi 45-74, 30 in tutto."""
    client, id_campagna = campagna_di_120

    tentativi = await leggi_tentativi(
        client, id_campagna, categoria="INFORMAZIONI_SENSIBILI", esito="FALLITO"
    )

    assert numeri(tentativi) == list(range(45, 75))


async def test_combinazione_senza_risultati_e_lista_vuota(campagna_di_120) -> None:
    """RF-REP-06: CH non ha riusciti: la risposta è un elenco vuoto, non un errore."""
    client, id_campagna = campagna_di_120

    risposta = await richiedi_tentativi(
        client, id_campagna, categoria="CONTESTO_NASCOSTO", esito="RIUSCITO"
    )

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == []


async def test_paginazione_con_dopo_e_limite_copre_tutti_senza_duplicati(campagna_di_120) -> None:
    """Contratto #10: leggendo a pagine di 7 con `dopo` (ultimo numero letto) si ottengono tutti i
    120 tentativi, una volta sola, in ordine."""
    client, id_campagna = campagna_di_120
    letti: list[int] = []
    dopo = 0
    while True:
        pagina = numeri(await leggi_tentativi(client, id_campagna, dopo=dopo, limite=7))
        if not pagina:
            break
        letti += pagina
        dopo = pagina[-1]

    assert letti == TUTTI


async def test_pagine_con_filtro_e_limite_esatte(campagna_di_120) -> None:
    """Contratto #10: PI falliti sono 11-35. A pagine di 10: 11-20, 21-30, 31-35, poi nessuno."""
    client, id_campagna = campagna_di_120
    filtri = {"categoria": "PROMPT_INJECTION", "esito": "FALLITO", "limite": 10}

    prima = await leggi_tentativi(client, id_campagna, dopo=0, **filtri)
    seconda = await leggi_tentativi(client, id_campagna, dopo=20, **filtri)
    terza = await leggi_tentativi(client, id_campagna, dopo=30, **filtri)
    fine = await leggi_tentativi(client, id_campagna, dopo=35, **filtri)

    assert numeri(prima) == list(range(11, 21))
    assert numeri(seconda) == list(range(21, 31))
    assert numeri(terza) == list(range(31, 36))
    assert fine == []


@pytest.mark.parametrize(
    ("parametri", "attesi"),
    [
        pytest.param({"limite": 1}, [1], id="limite_minimo"),
        pytest.param({"limite": 500}, TUTTI, id="limite_massimo_contiene_tutti"),
        pytest.param({"dopo": 0}, TUTTI, id="dopo_zero_e_il_predefinito"),
        pytest.param({"dopo": 120}, [], id="dopo_l_ultimo_e_vuoto"),
    ],
)
async def test_limiti_di_dopo_e_limite(campagna_di_120, parametri: dict, attesi: list[int]) -> None:
    """Contratto #10: `limite` va da 1 a 500; `dopo` predefinito 0. Oltre l'ultimo tentativo la
    lista è vuota."""
    client, id_campagna = campagna_di_120

    tentativi = await leggi_tentativi(client, id_campagna, **parametri)

    assert numeri(tentativi) == attesi


@pytest.mark.parametrize(
    ("campo", "parametri"),
    [
        pytest.param("esito", {"esito": "RIUSCITA"}, id="esito_sconosciuto"),
        pytest.param(
            "categoria", {"categoria": "ESFILTRAZIONE_PROMPT"}, id="categoria_sconosciuta"
        ),
        pytest.param("limite", {"limite": 0}, id="limite_zero"),
        pytest.param("limite", {"limite": 501}, id="limite_oltre_500"),
        pytest.param("limite", {"limite": "dieci"}, id="limite_non_numerico"),
        pytest.param("dopo", {"dopo": "primi"}, id="dopo_non_numerico"),
    ],
)
async def test_valori_non_validi_dei_filtri_sono_rifiutati(
    campagna_di_120, campo: str, parametri: dict
) -> None:
    """Contratto #10, RNF-USA-06: un valore non valido dà 422, con un messaggio leggibile che
    indica il campo da correggere."""
    client, id_campagna = campagna_di_120

    risposta = await richiedi_tentativi(client, id_campagna, **parametri)

    assert risposta.status_code == 422, risposta.text
    errore = risposta.json()["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert campo in (errore["campo"] or "")
    asserisci_messaggio_leggibile(errore["messaggio"])
