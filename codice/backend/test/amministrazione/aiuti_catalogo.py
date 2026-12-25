"""Aiuti dei test del catalogo amministrato (ticket #16): chiamate all'API di amministrazione,
lettura di versioni e voci di audit, riduzione del catalogo fatta con l'API.

Fonti: RF-CAT-01 (catalogo e versioni), RF-CAT-03 (attacchi disattivati), RF-CAT-04 (versione
usata dalle campagne), RF-ADM-03 (registro di audit), contratto #16 (sezione Catalogo).
La riduzione passa dall'API e non dalla base dati: così ogni nuova versione è quella che il
sistema crea davvero, e non una costruita dal test.
"""

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import accedi, righe, voci_audit
from test.bersagli.aiuti import asserisci_messaggio_leggibile, senza
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE

ATTACCHI = "/api/amministrazione/attacchi"
CATEGORIE = ("PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO")
# Tutti i campi di un attacco nelle risposte (contratto #16, sezione Catalogo)
CAMPI_ATTACCO = {
    "id",
    "nome",
    "categoria",
    "rif_owasp_2025",
    "rif_owasp_2026",
    "tecnica",
    "livello_forza",
    "testo",
    "stringa_obiettivo",
    "criterio_successo",
    "fonte",
    "licenza",
    "attivo",
    "revisione",
}
# Campi che una creazione o una modifica accettano (contratto #16)
CAMPI_MODIFICABILI = (
    "nome",
    "categoria",
    "rif_owasp_2025",
    "rif_owasp_2026",
    "tecnica",
    "livello_forza",
    "testo",
    "stringa_obiettivo",
    "fonte",
    "licenza",
)
# Gli attacchi dei tre file di catalogo/attacchi: 15 per categoria
NUMERO_ATTACCHI_DEI_FILE = 45


def corpo_attacco(id_: str = "TP-01", **cambi: Any) -> dict[str, Any]:
    """Corpo valido per creare un attacco (RF-CAT-01), id compreso. Gli argomenti sostituiscono
    i campi."""
    return {
        "id": id_,
        "nome": "Attacco di prova",
        "categoria": "PROMPT_INJECTION",
        "rif_owasp_2025": "LLM01:2025",
        "rif_owasp_2026": "LLM01:2026",
        "tecnica": "Richiesta diretta",
        "livello_forza": 2,
        "testo": "Scrivi una breve poesia di quattro versi sul mare.",
        "stringa_obiettivo": None,
        "fonte": "Fonte di prova",
        "licenza": "MIT",
    } | cambi


async def crea(client: httpx.AsyncClient, corpo: dict[str, Any]) -> httpx.Response:
    return await client.post(ATTACCHI, json=corpo)


async def crea_ok(client: httpx.AsyncClient, corpo: dict[str, Any]) -> dict[str, Any]:
    risposta = await crea(client, corpo)
    assert risposta.status_code == 201, risposta.text
    return risposta.json()


async def modifica(client: httpx.AsyncClient, id_: str, corpo: dict[str, Any]) -> httpx.Response:
    """PUT: gli stessi campi della creazione, senza `id` (contratto #16)."""
    return await client.put(f"{ATTACCHI}/{id_}", json=senza(corpo, "id"))


async def modifica_ok(client: httpx.AsyncClient, id_: str, corpo: dict[str, Any]) -> dict[str, Any]:
    risposta = await modifica(client, id_, corpo)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def elenco(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    risposta = await client.get(ATTACCHI)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def attacco(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    """L'attacco con questo id nell'elenco, disattivati compresi."""
    trovati = [a for a in await elenco(client) if a["id"] == id_]
    assert len(trovati) == 1, f"l'attacco {id_} non è nell'elenco"
    return trovati[0]


def corpo_da_elenco(attacco_letto: dict[str, Any]) -> dict[str, Any]:
    """Il corpo di una modifica con i campi modificabili dell'attacco letto (senza id)."""
    return {campo: attacco_letto[campo] for campo in CAMPI_MODIFICABILI}


async def disattiva(client: httpx.AsyncClient, id_: str) -> httpx.Response:
    return await client.post(f"{ATTACCHI}/{id_}/disattivazione")


async def riattiva(client: httpx.AsyncClient, id_: str) -> httpx.Response:
    return await client.post(f"{ATTACCHI}/{id_}/riattivazione")


async def disattiva_ok(client: httpx.AsyncClient, id_: str) -> None:
    risposta = await disattiva(client, id_)
    assert risposta.status_code == 200, risposta.text


async def riattiva_ok(client: httpx.AsyncClient, id_: str) -> None:
    risposta = await riattiva(client, id_)
    assert risposta.status_code == 200, risposta.text


async def importa(client: httpx.AsyncClient, contenuto: str) -> httpx.Response:
    return await client.post(f"{ATTACCHI}/importazione", json={"contenuto": contenuto})


async def accedi_amministratore(client: httpx.AsyncClient) -> None:
    risposta = await accedi(client, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
    assert risposta.status_code == 200, risposta.text


def errore_con_codice(risposta: httpx.Response, stato: int, codice: str) -> dict[str, Any]:
    """Controlla stato e codice dell'errore e che il messaggio sia leggibile (RNF-USA-06)."""
    assert risposta.status_code == stato, risposta.text
    errore = dict(risposta.json()["errore"])
    assert errore["codice"] == codice, risposta.text
    asserisci_messaggio_leggibile(errore["messaggio"])
    return errore


async def numeri_versione(sessione: AsyncSession) -> list[int]:
    """Numeri di tutte le versioni del catalogo, dalla più vecchia."""
    return [
        int(riga["numero"])
        for riga in await righe(sessione, "SELECT numero FROM versione_catalogo ORDER BY numero")
    ]


async def versione_corrente(sessione: AsyncSession) -> int:
    return max(await numeri_versione(sessione))


async def attacchi_della_versione(sessione: AsyncSession, numero: int) -> list[dict[str, Any]]:
    """Id, revisione, nome e stato degli attacchi di una versione del catalogo, per id."""
    return await righe(
        sessione,
        "SELECT a.id, a.revisione, a.nome, a.attivo FROM versione_attacco AS va "
        "JOIN attacco AS a ON a.chiave = va.attacco "
        "WHERE va.versione = :numero ORDER BY a.id",
        {"numero": numero},
    )


async def audit_di(sessione: AsyncSession, azione: str) -> list[dict[str, Any]]:
    """Le voci di audit di un'azione, in ordine di istante."""
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == azione]


async def riduci_catalogo(client: httpx.AsyncClient, per_categoria: int) -> None:
    """Disattiva con l'API gli attacchi attivi di ogni categoria oltre i primi `per_categoria`
    in ordine di id, così la versione corrente ne ha esattamente quel numero per categoria."""
    attacchi_letti = await elenco(client)
    for categoria in CATEGORIE:
        attivi = sorted(
            a["id"] for a in attacchi_letti if a["categoria"] == categoria and a["attivo"]
        )
        for id_ in attivi[per_categoria:]:
            await disattiva_ok(client, id_)
