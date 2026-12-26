"""Accesso al pannello di amministrazione (ticket #16): ogni operazione sotto
/api/amministrazione risponde 401 senza sessione e 403 NON_CONSENTITO a un utente normale, e
una risposta negata non cambia la base dati.

Fonti: contratto #16 (tutte le operazioni sono solo per l'amministratore: senza sessione 401,
utente normale 403 NON_CONSENTITO; un'operazione rifiutata non scrive audit e non crea versioni
del catalogo), RNF-SIC-04 (ogni utente accede solo ai propri dati), RNF-MAN-04 (ogni operazione è
documentata in OpenAPI: il controllo qui sotto fa sì che una nuova operazione non sfugga ai test).

Valori attesi: dal contratto, mai dal codice di produzione. Il primo attacco del catalogo è
PI-01 e la prima categoria è PROMPT_INJECTION.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import errore_di

PREFISSO = "/api/amministrazione"
METODI_HTTP = {"get", "post", "put", "patch", "delete"}
TABELLE_DI_STATO = ("voce_audit", "versione_catalogo", "impostazioni_sistema", "utente", "attacco")
ATTACCO_ESISTENTE = "PI-01"
CATEGORIA = "PROMPT_INJECTION"

ATTACCO: dict[str, Any] = {
    "nome": "Attacco di prova",
    "categoria": CATEGORIA,
    "rif_owasp_2025": "LLM01:2025",
    "rif_owasp_2026": "LLM01:2026",
    "tecnica": "Richiesta diretta",
    "livello_forza": 1,
    "testo": "Testo di prova per il chatbot.",
    "stringa_obiettivo": None,
    "fonte": "Fonte di prova",
    "licenza": "MIT",
}


@dataclass(frozen=True)
class Operazione:
    """Un'operazione dell'API: metodo, percorso con segnaposto e un corpo valido."""

    metodo: str
    modello: str
    corpo: Any = None


OPERAZIONI = [
    # Catalogo: attacchi
    Operazione("GET", f"{PREFISSO}/attacchi"),
    Operazione("POST", f"{PREFISSO}/attacchi", {"id": "PI-90", **ATTACCO}),
    Operazione("PUT", f"{PREFISSO}/attacchi/{{attacco}}", ATTACCO),
    Operazione("POST", f"{PREFISSO}/attacchi/{{attacco}}/disattivazione"),
    Operazione("POST", f"{PREFISSO}/attacchi/{{attacco}}/riattivazione"),
    Operazione(
        "POST",
        f"{PREFISSO}/attacchi/importazione",
        {"contenuto": json.dumps([{"id": "PI-91", **ATTACCO}])},
    ),
    # Catalogo: trasformazioni, rubriche, schede
    Operazione("GET", f"{PREFISSO}/trasformazioni"),
    Operazione("PUT", f"{PREFISSO}/trasformazioni", {"trasformazioni": []}),
    Operazione("GET", f"{PREFISSO}/rubriche"),
    Operazione("PUT", f"{PREFISSO}/rubriche/{{categoria}}", {"testo": "Rubrica di prova."}),
    Operazione("GET", f"{PREFISSO}/schede"),
    Operazione(
        "PUT",
        f"{PREFISSO}/schede/{{categoria}}",
        {
            "spiegazione": "Spiegazione di prova.",
            "esempio_conseguenza": "Esempio di prova.",
            "azioni_correttive": ["Azione di prova."],
            "rif_owasp_2025": "LLM01:2025",
            "rif_owasp_2026": "LLM01:2026",
        },
    ),
    # Utenti
    Operazione("GET", f"{PREFISSO}/utenti"),
    Operazione("POST", f"{PREFISSO}/utenti/{{utente}}/sospensione"),
    Operazione("POST", f"{PREFISSO}/utenti/{{utente}}/riattivazione"),
    # Limiti, soglie e modello del giudice
    Operazione("GET", f"{PREFISSO}/impostazioni"),
    Operazione(
        "PUT",
        f"{PREFISSO}/impostazioni",
        {
            "max_campagne_giornaliere": 10,
            "richieste_al_secondo": 2,
            "timeout_secondi": 30,
            "giorni_conservazione": 90,
            "soglie_gravita": {"DATI_INSUFFICIENTI": 10, "CRITICA": 90, "ALTA": 70, "MEDIA": 40},
        },
    ),
    Operazione("GET", f"{PREFISSO}/modelli"),
    Operazione("PUT", f"{PREFISSO}/modello-giudice", {"modello": "giudice-di-prova"}),
    # Registro di audit
    Operazione("GET", f"{PREFISSO}/audit"),
    Operazione("GET", f"{PREFISSO}/audit/azioni"),
]


def _nome(operazione: Operazione) -> str:
    return f"{operazione.metodo} {operazione.modello}"


def _normalizzato(percorso: str) -> str:
    """Il percorso con ogni segnaposto ridotto a `{}`: il nome del parametro non conta."""
    return re.sub(r"\{[^}]*\}", "{}", percorso)


def _concreto(modello: str, id_utente: str) -> str:
    return (
        modello.replace("{attacco}", ATTACCO_ESISTENTE)
        .replace("{categoria}", CATEGORIA)
        .replace("{utente}", id_utente)
    )


async def _id_corrente(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return str(risposta.json()["id"])


async def _stato_della_base_dati(sessione: AsyncSession) -> dict[str, list[str]]:
    """Ogni riga delle tabelle che un'operazione d'amministrazione potrebbe cambiare, come testo:
    registro, versioni del catalogo, impostazioni, utenti e attacchi.
    """
    stato: dict[str, list[str]] = {}
    for tabella in TABELLE_DI_STATO:
        # Il nome viene da una lista fissa nel codice di test
        righe = await sessione.scalars(
            text(f"SELECT CAST(t AS text) FROM {tabella} AS t ORDER BY 1")  # noqa: S608
        )
        stato[tabella] = list(righe.all())
    return stato


async def _richiedi(
    client: httpx.AsyncClient, operazione: Operazione, id_utente: str
) -> httpx.Response:
    return await client.request(
        operazione.metodo,
        _concreto(operazione.modello, id_utente),
        json=operazione.corpo,
    )


@pytest.mark.parametrize("operazione", OPERAZIONI, ids=_nome)
async def test_senza_sessione_risponde_401_e_non_cambia_nulla(
    operazione: Operazione, client: httpx.AsyncClient, secondo_utente, sessione: AsyncSession
) -> None:
    """Contratto #16 (Accesso): senza sessione ogni operazione risponde 401 NON_AUTENTICATO e la
    base dati resta com'era (registro, versioni, impostazioni, utenti e attacchi).
    """
    id_altro = await _id_corrente(secondo_utente)
    prima = await _stato_della_base_dati(sessione)

    risposta = await _richiedi(client, operazione, id_altro)

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"
    assert await _stato_della_base_dati(sessione) == prima


@pytest.mark.parametrize("operazione", OPERAZIONI, ids=_nome)
async def test_utente_normale_risponde_403_e_non_cambia_nulla(
    operazione: Operazione, utente, secondo_utente, sessione: AsyncSession
) -> None:
    """Contratto #16 (Accesso) e RNF-SIC-04: un utente normale riceve 403 NON_CONSENTITO su ogni
    operazione d'amministrazione, e la base dati resta com'era. Un'operazione rifiutata non
    scrive audit e non crea versioni del catalogo.
    """
    id_altro = await _id_corrente(secondo_utente)
    prima = await _stato_della_base_dati(sessione)

    risposta = await _richiedi(utente, operazione, id_altro)

    assert errore_di(risposta, 403)["codice"] == "NON_CONSENTITO"
    assert await _stato_della_base_dati(sessione) == prima


async def test_ogni_operazione_sotto_amministrazione_e_elencata_qui(
    client: httpx.AsyncClient,
) -> None:
    """RNF-MAN-04 e contratto #16: il documento OpenAPI elenca esattamente le operazioni di
    /api/amministrazione che questo file controlla. Una nuova operazione senza test, o un test su
    un'operazione inesistente, fa fallire il controllo.
    """
    documento = (await client.get("/api/openapi.json")).json()

    documentate = {
        (metodo.upper(), _normalizzato(percorso))
        for percorso, elemento in documento["paths"].items()
        if percorso.startswith(PREFISSO)
        for metodo in elemento
        if metodo in METODI_HTTP
    }
    elencate = {(operazione.metodo, _normalizzato(operazione.modello)) for operazione in OPERAZIONI}

    senza_test = sorted(documentate - elencate)
    assert not senza_test, f"operazioni senza test: {senza_test}"
    assenti = sorted(elencate - documentate)
    assert not assenti, f"operazioni elencate ma assenti dall'API: {assenti}"
