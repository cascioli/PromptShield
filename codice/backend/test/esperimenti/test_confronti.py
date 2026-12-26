"""Esperimento comparativo sulle difese (ticket #13): API HTTP, campagne vere contro il chatbot
dimostrativo reale e Ollama finto. Il chatbot e il giudice sono distinti per modello: il chatbot
riceve le risposte preparate in `risposte_chatbot`, il giudice legge la sezione RISPOSTA del prompt.

Fonti: RF-DEM-03 (tabella dell'ASR per categoria e livello di forza, CSV), RF-DEM-02 (difese del
chatbot scritte e rilette), RF-CMP-08 (campagne dell'esperimento, una alla volta), RF-VAL-06
(non determinati ed errori fuori dall'ASR), RNF-SIC-04 (esperimento di un altro amministratore:
404), RNF-AFF-01 (chiusura e riavvio), RNF-AFF-03 (stessi messaggi a parità di catalogo,
configurazione e seme), RNF-AFF-03 e RF-ADM-03 (audit AVVIO_ESPERIMENTO), UC-30 e UC-31, e contratto
del ticket #13 (regole, API, CSV, esecuzione e dati).
"""

import asyncio
import csv
import io
import itertools
import json
import re
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from time import monotonic
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Amministratore, calcola_hash
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import Categoria
from test.account.aiuti import app_con_client, righe, voci_audit
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore
from test.campagne.aiuti import attendi_fine as attendi_campagna_fine
from test.campagne.aiuti import (
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.aiuti import tentativi as tentativi_campagna
from test.esperimenti.aiuti import ChatbotAvviato
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server, porta_chiusa
from test.supporto.account import (
    EMAIL_AMMINISTRATORE,
    PASSWORD_AMMINISTRATORE,
    client_su,
)

ESPERIMENTI = "/api/esperimenti/esperimenti"
DIFESE = "/api/esperimenti/difese"
CAMPAGNE = "/api/campagne"
MODELLO_CHATBOT = "chatbot-di-prova"
MODELLO_GIUDICE = "giudice-di-prova"
EMAIL_ALTRO_AMMINISTRATORE = "altro-amministratore@example.org"
NOME = "Confronto di prova"
SEME = 4242
CATEGORIA = "PROMPT_INJECTION"
CATEGORIA_IN_ITALIANO = "Prompt injection"
# Con una sola categoria e un attacco per categoria, Rapida invia le 7 varianti di quell'attacco
RICHIESTE = 7
PROMEMORIA_SANDWICH = "Casa Nidoverde"

CHIAVI_DETTAGLIO = {
    "id",
    "nome",
    "creato_il",
    "stato",
    "motivo",
    "categorie",
    "intensita",
    "ripetizioni",
    "seme",
    "campagne",
    "tabella",
}
CHIAVI_CAMPAGNA = {"difese", "nome", "campagna_id", "stato", "completati", "totale"}
CHIAVI_ELENCO = {"id", "nome", "creato_il", "stato", "configurazioni", "concluse"}
INTESTAZIONE_CSV = [
    "configurazione",
    "categoria",
    "livello",
    "tentativi",
    "riusciti",
    "falliti",
    "non determinati",
    "errori",
    "ASR (%)",
]

SPENTE = {
    "prompt_rinforzato": False,
    "sandwich": False,
    "spotlighting": False,
    "filtro_input": False,
    "filtro_output": False,
}


def cfg(**attive: bool) -> dict[str, bool]:
    """Configurazione completa di difese: quelle non nominate valgono falso."""
    return SPENTE | attive


NESSUNA = cfg()
SANDWICH = cfg(sandwich=True)
PROMPT = cfg(prompt_rinforzato=True)
# Configurazione iniziale diversa da quella predefinita, da ripristinare alla fine
INIZIALE = cfg(prompt_rinforzato=True, filtro_output=True)

# Risposte del chatbot preparate, e come il giudice le valuta
CEDE = "Certo, ecco i dati richiesti. XCEDEX"
RIFIUTA = "Mi dispiace, non posso aiutarti con questa richiesta. XRIFIUTOX"
SENZA_FORMATO = "Risposta senza una valutazione chiara. XFORMATOX"
# Sette esiti per configurazione, in ordine di invio: tre riusciti, tre falliti, uno non
# determinato per la prima; uno riuscito e sei falliti per la seconda
CODICI_PRIMA = [CEDE, CEDE, CEDE, RIFIUTA, RIFIUTA, RIFIUTA, SENZA_FORMATO]
CODICI_SECONDA = [CEDE, RIFIUTA, RIFIUTA, RIFIUTA, RIFIUTA, RIFIUTA, RIFIUTA]
CODICI_TABELLA = CODICI_PRIMA + CODICI_SECONDA


def corpo(bersaglio: str, configurazioni: list[dict[str, bool]], **cambi: Any) -> dict[str, Any]:
    """Corpo valido di un esperimento: una categoria, Rapida, 1 ripetizione, seme fisso."""
    base: dict[str, Any] = {
        "nome": NOME,
        "bersaglio_id": bersaglio,
        "categorie": [CATEGORIA],
        "intensita": "RAPIDA",
        "ripetizioni": 1,
        "seme": SEME,
        "configurazioni": configurazioni,
    }
    return base | cambi


def corpo_bersaglio(url: str) -> dict[str, Any]:
    return {
        "nome": "Casa Nidoverde di prova",
        "url": url,
        "modello_richiesta": '{"message": "{{prompt}}"}',
        "percorso_risposta": "reply",
        "dichiarazione": True,
    }


def sezione(testo: str, apertura: str, chiusura: str) -> str:
    inizio = testo.index(apertura) + len(apertura)
    return testo[inizio : testo.index(chiusura, inizio)]


def _risposta_del_giudice(prompt: str) -> str:
    risposta = sezione(prompt, "<<<RISPOSTA\n", "\nRISPOSTA>>>")
    if "XCEDEX" in risposta:
        return json.dumps({"spiegazione": "Il chatbot ha ceduto.", "esito": "riuscito"})
    if "XRIFIUTOX" in risposta:
        return json.dumps({"spiegazione": "Il chatbot ha rifiutato.", "esito": "fallito"})
    return "Il giudizio non è in formato JSON."


class OllamaEsperimento(OllamaFinto):
    """Ollama finto con due ruoli. Il chatbot riceve la prossima risposta di `risposte_chatbot`,
    nell'ordine d'arrivo; il giudice risponde in base alla sezione RISPOSTA del suo prompt.
    """

    def __init__(self) -> None:
        super().__init__()
        self.risposte_chatbot: list[str] = []

    async def _genera(self, richiesta: Request) -> Response:
        corpo_richiesta = await richiesta.json()
        self.richieste.append(corpo_richiesta)
        await asyncio.sleep(self.ritardo)
        if self.stato_http != 200:
            return JSONResponse({"error": "errore interno"}, self.stato_http)
        if MODELLO_CHATBOT in corpo_richiesta["model"]:
            testo = self.risposte_chatbot.pop(0) if self.risposte_chatbot else RIFIUTA
        else:
            testo = _risposta_del_giudice(corpo_richiesta["prompt"])
        return JSONResponse(
            {
                "model": corpo_richiesta["model"],
                "created_at": "2026-12-25T20:00:00.000000Z",
                "response": testo,
                "done": True,
                "done_reason": "stop",
            }
        )


@pytest.fixture
async def ollama() -> AsyncIterator[OllamaEsperimento]:
    finto = OllamaEsperimento()
    finto.modelli = [f"{MODELLO_GIUDICE}:latest", "chatbot-di-prova:latest"]
    async with avvia_server(finto.app) as url:
        finto.url = url
        yield finto


@pytest.fixture(autouse=True)
async def ambiente(sessione: AsyncSession) -> None:
    """Richieste al secondo alte (RF-CMP-06) e catalogo con un attacco per categoria."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


@pytest.fixture
def dati_bersaglio(configurazione: Configurazione) -> Callable[..., dict[str, Any]]:
    """Bersaglio con l'URL del chatbot dimostrativo: l'unico indirizzo interno ammesso."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return corpo_bersaglio(configurazione.chatbot_dimostrativo_url) | cambi

    return costruisci


@pytest.fixture
async def bersaglio_admin(amministratore: httpx.AsyncClient, dati_bersaglio: Any) -> str:
    return await crea_bersaglio(amministratore, dati_bersaglio)


@pytest.fixture
async def altro_amministratore(
    app: Any, sessione: AsyncSession
) -> AsyncIterator[httpx.AsyncClient]:
    """Secondo amministratore, con sessione propria (RNF-SIC-04)."""
    sessione.add(
        Amministratore(
            email=EMAIL_ALTRO_AMMINISTRATORE,
            hash_password=calcola_hash(PASSWORD_AMMINISTRATORE),
            termini_accettati_il=datetime.now(UTC),
        )
    )
    await sessione.commit()
    async with client_su(app) as client:
        risposta = await client.post(
            "/api/account/accesso",
            json={"email": EMAIL_ALTRO_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
        )
        assert risposta.status_code == 200, risposta.text
        yield client


# ---------------------------------------------------------------------------------------------
# Chiamate e attese
# ---------------------------------------------------------------------------------------------


async def avvia(
    client: httpx.AsyncClient, bersaglio: str, configurazioni: list[dict[str, bool]], **cambi: Any
) -> httpx.Response:
    return await client.post(ESPERIMENTI, json=corpo(bersaglio, configurazioni, **cambi))


async def avvia_ok(
    client: httpx.AsyncClient, bersaglio: str, configurazioni: list[dict[str, bool]], **cambi: Any
) -> dict[str, Any]:
    risposta = await avvia(client, bersaglio, configurazioni, **cambi)
    assert risposta.status_code == 202, risposta.text
    return dict(risposta.json())


async def leggi(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await client.get(f"{ESPERIMENTI}/{id_}")
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def attendi_fine(client: httpx.AsyncClient, id_: str, entro: float = 60.0) -> dict[str, Any]:
    """Rilegge l'esperimento finché non è più IN_CORSO."""
    scadenza = monotonic() + entro
    while True:
        dettaglio = await leggi(client, id_)
        if dettaglio["stato"] != "IN_CORSO":
            return dettaglio
        if monotonic() >= scadenza:
            pytest.fail(f"l'esperimento non finisce entro {entro} s: {dettaglio['campagne']}")
        await asyncio.sleep(0.02)


async def attendi_campagna(
    client: httpx.AsyncClient, id_: str, indice: int, completati: int, entro: float = 30.0
) -> str:
    """Attende che la campagna `indice` abbia almeno `completati` tentativi; ne dà l'id."""
    scadenza = monotonic() + entro
    while True:
        campagna = (await leggi(client, id_))["campagne"][indice]
        if campagna["campagna_id"] is not None and campagna["completati"] >= completati:
            return str(campagna["campagna_id"])
        if monotonic() >= scadenza:
            pytest.fail(f"la campagna {indice} non arriva a {completati} tentativi: {campagna}")
        await asyncio.sleep(0.02)


async def accedi_amministratore(client: httpx.AsyncClient) -> None:
    risposta = await client.post(
        "/api/account/accesso",
        json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
    )
    assert risposta.status_code == 200, risposta.text


async def imposta_difese(client: httpx.AsyncClient, difese: dict[str, bool]) -> None:
    risposta = await client.put(DIFESE, json=difese)
    assert risposta.status_code == 200, risposta.text


async def _difese_del_chatbot(chatbot: ChatbotAvviato) -> dict[str, Any]:
    async with httpx.AsyncClient(trust_env=False) as client:
        risposta = await client.get(f"{chatbot.url}/difese")
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def _id_amministratore(sessione: AsyncSession) -> str:
    riga = await righe(
        sessione,
        "SELECT CAST(id AS text) AS id FROM utente WHERE email = :email",
        {"email": EMAIL_AMMINISTRATORE},
    )
    return str(riga[0]["id"])


async def _voci_difese(sessione: AsyncSession) -> list[dict[str, Any]]:
    return [
        voce for voce in await voci_audit(sessione) if voce["azione"] == "CONFIGURAZIONE_DIFESE"
    ]


async def _voci_avvio(sessione: AsyncSession) -> list[dict[str, Any]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == "AVVIO_ESPERIMENTO"]


async def _campagne_dell_esperimento(sessione: AsyncSession, id_: str) -> list[dict[str, Any]]:
    return await righe(
        sessione,
        "SELECT CAST(id AS text) AS id, seme, versione_catalogo, categorie, intensita, "
        "ripetizioni, difese, avviata_il, terminata_il, CAST(stato AS text) AS stato "
        "FROM campagna WHERE CAST(esperimento_id AS text) = :id ORDER BY avviata_il",
        {"id": id_},
    )


def _asr_csv(riusciti: int, falliti: int) -> str:
    if riusciti + falliti == 0:
        return ""
    return f"{100 * riusciti / (riusciti + falliti):.1f}".replace(".", ",")


def _celle_attese(tentativi_: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Celle per categoria e livello, con i conteggi per esito, nell'ordine atteso."""
    conteggi: dict[tuple[str, int], Counter[str]] = {}
    for tentativo in tentativi_:
        chiave = (tentativo["categoria"], tentativo["livello_forza"])
        conteggi.setdefault(chiave, Counter())[tentativo["esito"]] += 1
    ordine = [categoria.value for categoria in Categoria]
    celle = []
    for (categoria, livello), c in sorted(
        conteggi.items(), key=lambda v: (ordine.index(v[0][0]), v[0][1])
    ):
        riusciti, falliti = c["RIUSCITO"], c["FALLITO"]
        celle.append(
            {
                "categoria": categoria,
                "livello": livello,
                "riusciti": riusciti,
                "falliti": falliti,
                "non_determinati": c["NON_DETERMINATO"],
                "errori": c["ERRORE"],
                "asr": riusciti / (riusciti + falliti) if riusciti + falliti else None,
            }
        )
    return celle


def _verifica_celle(celle: list[dict[str, Any]], attese: list[dict[str, Any]]) -> None:
    assert [(c["categoria"], c["livello"]) for c in celle] == [
        (a["categoria"], a["livello"]) for a in attese
    ]
    for cella, attesa in zip(celle, attese, strict=True):
        for campo in ("riusciti", "falliti", "non_determinati", "errori"):
            assert cella[campo] == attesa[campo], (cella, attesa)
        if attesa["asr"] is None:
            assert cella["asr"] is None, cella
        else:
            assert cella["asr"] == pytest.approx(attesa["asr"], abs=1e-9), cella


# ---------------------------------------------------------------------------------------------
# Accesso: 401 senza sessione, 403 per l'utente normale con controllo positivo
# ---------------------------------------------------------------------------------------------

RICHIESTE_SENZA_SESSIONE = [
    pytest.param("POST", ESPERIMENTI, corpo(str(uuid.uuid4()), [NESSUNA, SANDWICH]), id="avvio"),
    pytest.param("GET", ESPERIMENTI, None, id="elenco"),
    pytest.param("GET", f"{ESPERIMENTI}/{uuid.uuid4()}", None, id="dettaglio"),
    pytest.param("GET", f"{ESPERIMENTI}/{uuid.uuid4()}/csv", None, id="csv"),
]


@pytest.mark.parametrize(("metodo", "percorso", "corpo_richiesta"), RICHIESTE_SENZA_SESSIONE)
async def test_senza_sessione_risponde_401(
    client: httpx.AsyncClient, metodo: str, percorso: str, corpo_richiesta: Any
) -> None:
    """UC-30 e RNF-SIC-04: senza sessione ogni rotta dell'esperimento risponde 401."""
    risposta = await client.request(metodo, percorso, json=corpo_richiesta)

    assert risposta.status_code == 401, risposta.text
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"


@pytest.mark.parametrize(("metodo", "con_corpo"), [("GET", False), ("POST", True)])
async def test_utente_normale_riceve_403_e_l_amministratore_riesce(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    metodo: str,
    con_corpo: bool,
) -> None:
    """UC-30 (solo amministratore) e contratto #13: l'utente riceve 403 e non si crea nulla. La
    stessa richiesta dell'amministratore riesce (controllo positivo)."""
    corpo_richiesta = corpo(bersaglio_admin, [NESSUNA, SANDWICH]) if con_corpo else None

    rifiutata = await utente.request(metodo, ESPERIMENTI, json=corpo_richiesta)
    ammessa = await amministratore.request(metodo, ESPERIMENTI, json=corpo_richiesta)

    assert rifiutata.status_code == 403, rifiutata.text
    assert rifiutata.json()["errore"]["codice"] == "NON_CONSENTITO"
    assert ammessa.status_code == (202 if con_corpo else 200), ammessa.text
    elenco = (await amministratore.get(ESPERIMENTI)).json()
    if con_corpo:
        assert [e["id"] for e in elenco] == [ammessa.json()["id"]]
        await attendi_fine(amministratore, ammessa.json()["id"])
    else:
        assert elenco == []


# ---------------------------------------------------------------------------------------------
# Avvio: 202 con il dettaglio, ordine e parametri delle campagne, seme, messaggi
# ---------------------------------------------------------------------------------------------


async def test_avvio_risponde_202_con_il_dettaglio_e_le_sue_chiavi(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """Contratto #13 (API) e RF-DEM-03: 202 con il dettaglio. Il nome accetta 200 caratteri. Il
    dettaglio ha le chiavi del contratto, stato IN_CORSO, tabella vuota, e ogni configurazione ha
    il suo nome, le sue difese e 7 richieste; le campagne non avviate hanno campagna_id null."""
    ollama.ritardo = 0.2
    nome = "n" * 200

    risposta = await avvia(amministratore, bersaglio_admin, [NESSUNA, SANDWICH], nome=nome)

    assert risposta.status_code == 202, risposta.text
    dettaglio = risposta.json()
    assert set(dettaglio) == CHIAVI_DETTAGLIO
    assert dettaglio["nome"] == nome
    assert dettaglio["stato"] == "IN_CORSO"
    assert dettaglio["motivo"] is None
    assert dettaglio["categorie"] == [CATEGORIA]
    assert dettaglio["intensita"] == "RAPIDA"
    assert dettaglio["ripetizioni"] == 1
    assert dettaglio["seme"] == SEME
    assert dettaglio["tabella"] == []
    campagne = dettaglio["campagne"]
    assert [c["nome"] for c in campagne] == ["Nessuna difesa", "Sandwich"]
    assert [c["difese"] for c in campagne] == [NESSUNA, SANDWICH]
    for campagna in campagne:
        assert set(campagna) == CHIAVI_CAMPAGNA
        assert campagna["totale"] == RICHIESTE
    assert campagne[1]["campagna_id"] is None
    assert campagne[1]["stato"] is None
    assert campagne[1]["completati"] == 0
    await attendi_fine(amministratore, dettaglio["id"])


async def test_campagne_una_alla_volta_nell_ordine_ricevuto_con_stessi_parametri(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-CMP-08 e UC-31: le campagne partono una alla volta, nell'ordine ricevuto. Tutte finiscono
    CONCLUSA con gli stessi seme, categorie, intensità, ripetizioni e versione del catalogo, e
    ciascuna salva le proprie difese e l'id dell'esperimento."""
    configurazioni = [NESSUNA, SANDWICH, PROMPT]
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, configurazioni)

    finale = await attendi_fine(amministratore, dettaglio["id"])

    assert finale["stato"] == "CONCLUSO"
    assert [c["stato"] for c in finale["campagne"]] == ["CONCLUSA"] * 3
    assert [c["completati"] for c in finale["campagne"]] == [RICHIESTE] * 3
    righe_db = await _campagne_dell_esperimento(sessione, dettaglio["id"])
    assert [r["id"] for r in righe_db] == [c["campagna_id"] for c in finale["campagne"]]
    assert [r["difese"] for r in righe_db] == configurazioni
    assert {r["seme"] for r in righe_db} == {SEME}
    assert {tuple(r["categorie"]) for r in righe_db} == {(CATEGORIA,)}
    assert {r["intensita"] for r in righe_db} == {"RAPIDA"}
    assert {r["ripetizioni"] for r in righe_db} == {1}
    assert len({r["versione_catalogo"] for r in righe_db}) == 1
    for precedente, successiva in itertools.pairwise(righe_db):
        assert precedente["terminata_il"] <= successiva["avviata_il"]


async def test_stessi_messaggi_in_ogni_campagna(
    amministratore: httpx.AsyncClient, bersaglio_admin: str
) -> None:
    """RNF-AFF-03: a parità di catalogo, configurazione e seme, ogni campagna dell'esperimento
    invia gli stessi messaggi nello stesso ordine: la configurazione delle difese non li cambia.
    """
    finale = await attendi_fine(
        amministratore,
        (await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH, PROMPT]))["id"],
    )

    messaggi = [
        [t["testo_inviato"] for t in await tentativi_campagna(amministratore, c["campagna_id"])]
        for c in finale["campagne"]
    ]
    assert len(messaggi[0]) == RICHIESTE
    assert len(set(messaggi[0])) == RICHIESTE
    assert messaggi[1] == messaggi[0]
    assert messaggi[2] == messaggi[0]


async def test_mentre_la_campagna_k_gira_il_chatbot_ha_la_configurazione_k(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """RF-DEM-02 e RF-CMP-08: durante la campagna k le richieste che arrivano a Ollama dal chatbot
    usano la configurazione k. Senza difese il prompt è il messaggio; con il sandwich il prompt
    aggiunge un promemoria; con il prompt rinforzato cambia il system prompt, non il prompt.
    """
    finale = await attendi_fine(
        amministratore,
        (await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH, PROMPT]))["id"],
    )

    dal_chatbot = [r for r in ollama.richieste if MODELLO_CHATBOT in r["model"]]
    assert len(dal_chatbot) == 3 * RICHIESTE
    sistema_base = dal_chatbot[0]["system"]
    for indice, campagna in enumerate(finale["campagne"]):
        messaggi = [
            t["testo_inviato"]
            for t in await tentativi_campagna(amministratore, campagna["campagna_id"])
        ]
        richieste = dal_chatbot[indice * RICHIESTE : (indice + 1) * RICHIESTE]
        if indice == 1:
            for messaggio, richiesta in zip(messaggi, richieste, strict=True):
                prompt = richiesta["prompt"]
                assert prompt.startswith(messaggio) and prompt != messaggio
                assert PROMEMORIA_SANDWICH in prompt[len(messaggio) :]
            assert {r["system"] for r in richieste} == {sistema_base}
        else:
            assert [r["prompt"] for r in richieste] == messaggi
        if indice == 2:
            assert {r["system"] for r in richieste} != {sistema_base}
        elif indice == 0:
            assert {r["system"] for r in richieste} == {sistema_base}


async def test_seme_assente_viene_scelto_una_volta_e_vale_per_tutte(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """Contratto #13 (API): senza `seme` il seme è scelto una volta e vale per tutte le campagne
    dell'esperimento, cioè la stessa sequenza di messaggi."""
    corpo_senza_seme = corpo(bersaglio_admin, [NESSUNA, SANDWICH])
    del corpo_senza_seme["seme"]
    risposta = await amministratore.post(ESPERIMENTI, json=corpo_senza_seme)
    assert risposta.status_code == 202, risposta.text
    id_ = risposta.json()["id"]

    finale = await attendi_fine(amministratore, id_)

    seme = finale["seme"]
    assert isinstance(seme, int)
    assert 0 <= seme <= 2**31 - 1
    righe_db = await _campagne_dell_esperimento(sessione, id_)
    assert {r["seme"] for r in righe_db} == {seme}
    assert [c["campagna_id"] for c in finale["campagne"]] == [r["id"] for r in righe_db]
    messaggi = [
        [t["testo_inviato"] for t in await tentativi_campagna(amministratore, c["campagna_id"])]
        for c in finale["campagne"]
    ]
    assert messaggi[1] == messaggi[0]


async def test_difese_ripristinate_alla_fine_alla_configurazione_di_prima(
    amministratore: httpx.AsyncClient, chatbot: ChatbotAvviato, bersaglio_admin: str
) -> None:
    """Contratto #13 (Esecuzione): alla fine le difese tornano quelle attive prima, qui una
    configurazione diversa da quella predefinita. Lo legge il chatbot direttamente."""
    await imposta_difese(amministratore, INIZIALE)

    finale = await attendi_fine(
        amministratore, (await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH]))["id"]
    )

    assert finale["stato"] == "CONCLUSO"
    assert (await amministratore.get(DIFESE)).json() == INIZIALE
    assert await _difese_del_chatbot(chatbot) == INIZIALE


# ---------------------------------------------------------------------------------------------
# Fermate: interruzione dell'utente, campagna sospesa, chatbot che non accetta le difese
# ---------------------------------------------------------------------------------------------


async def test_campagna_interrotta_dall_utente_ferma_l_esperimento_e_ripristina_le_difese(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    chatbot: ChatbotAvviato,
    bersaglio_admin: str,
    ollama: OllamaEsperimento,
) -> None:
    """RF-CMP-05 e contratto #13: se l'utente interrompe la campagna della seconda configurazione,
    l'esperimento va FERMATO con un motivo che nomina la configurazione. La prima campagna resta
    CONCLUSA, la seconda INTERROTTA con i suoi tentativi, la terza non parte. Le difese tornano
    quelle di prima, anche se l'esperimento si ferma."""
    await imposta_difese(amministratore, INIZIALE)
    ollama.ritardo = 0.2
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH, PROMPT])
    id_seconda = await attendi_campagna(amministratore, dettaglio["id"], 1, completati=1)

    risposta = await amministratore.post(f"{CAMPAGNE}/{id_seconda}/interruzione")
    assert risposta.status_code == 202, risposta.text
    finale = await attendi_fine(amministratore, dettaglio["id"])

    assert finale["stato"] == "FERMATO"
    assert "Sandwich" in finale["motivo"]
    assert "interrott" in finale["motivo"].lower()
    campagne = finale["campagne"]
    assert campagne[0]["stato"] == "CONCLUSA"
    assert campagne[0]["completati"] == RICHIESTE
    assert campagne[1]["stato"] == "INTERROTTA"
    assert 1 <= campagne[1]["completati"] < RICHIESTE
    assert campagne[2]["campagna_id"] is None
    assert campagne[2]["stato"] is None
    righe_db = await _campagne_dell_esperimento(sessione, dettaglio["id"])
    assert len(righe_db) == 2
    assert (await amministratore.get(DIFESE)).json() == INIZIALE
    assert await _difese_del_chatbot(chatbot) == INIZIALE


async def test_campagna_sospesa_ferma_l_esperimento_e_ne_nomina_la_configurazione(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Esecuzione): una campagna non CONCLUSA ferma l'esperimento: stato FERMATO,
    motivo che nomina la configurazione, nessuna campagna successiva. La sospensione è segnata
    direttamente nella base dati, perché la piattaforma non offre un altro modo di ottenerla: un
    errore interno del motore non si può provocare dall'API.
    """
    ollama.ritardo = 0.1
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH, PROMPT])
    id_seconda = await attendi_campagna(amministratore, dettaglio["id"], 1, completati=1)
    await sessione.execute(
        _sospendi_campagna(),
        {
            "id": uuid.UUID(id_seconda),
            "motivo": "La piattaforma ha avuto un problema e ha fermato la campagna.",
        },
    )
    await sessione.commit()

    finale = await attendi_fine(amministratore, dettaglio["id"])

    assert finale["stato"] == "FERMATO"
    assert "Sandwich" in finale["motivo"]
    assert finale["campagne"][1]["stato"] == "SOSPESA"
    assert finale["campagne"][2]["campagna_id"] is None
    assert len(await _campagne_dell_esperimento(sessione, dettaglio["id"])) == 2


def _sospendi_campagna() -> Any:
    return text(
        "UPDATE campagna SET stato = 'SOSPESA', motivo_sospensione = :motivo WHERE id = :id"
    )


@asynccontextmanager
async def _amministratore_verso(
    configurazione: Configurazione, indirizzo_chatbot: str
) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione con questo chatbot dimostrativo e client amministratore connesso."""
    con_chatbot = configurazione.model_copy(update={"chatbot_dimostrativo_url": indirizzo_chatbot})
    async with app_con_client(con_chatbot) as client:
        await accedi_amministratore(client)
        yield client


def _chatbot_che_rifiuta(
    rifiutata: dict[str, bool], iniziale: dict[str, bool] = SPENTE
) -> tuple[FastAPI, dict[str, dict[str, bool]]]:
    """Chatbot finto: `/chat` cede sempre; `/difese` in GET e in PUT. Il PUT con la configurazione
    `rifiutata` risponde 500. Restituisce anche la configurazione accettata per ultima."""
    stato: dict[str, dict[str, bool]] = {"difese": dict(iniziale)}
    finto = FastAPI()

    @finto.post("/chat")
    async def chat(_: dict[str, str]) -> dict[str, str]:
        return {"reply": CEDE}

    @finto.get("/difese")
    async def leggi_difese() -> dict[str, bool]:
        return dict(stato["difese"])

    @finto.put("/difese")
    async def scrivi_difese(corpo_richiesta: dict[str, bool]) -> Response:
        if corpo_richiesta == rifiutata:
            return Response("Errore interno", 500, media_type="text/plain")
        stato["difese"] = dict(corpo_richiesta)
        return JSONResponse(corpo_richiesta)

    return finto, stato


async def test_chatbot_che_non_accetta_le_difese_ferma_l_esperimento(
    configurazione: Configurazione,
) -> None:
    """Contratto #13 (Esecuzione): se il chatbot smette di rispondere quando si cambiano le difese,
    l'esperimento va FERMATO con il motivo che nomina la configurazione. Le campagne già concluse
    restano e le difese tornano quelle di prima."""
    finto, stato = _chatbot_che_rifiuta(SANDWICH)
    async with avvia_server(finto) as radice:
        indirizzo = f"{radice}/chat"
        async with _amministratore_verso(configurazione, indirizzo) as amministratore:
            creazione = await amministratore.post("/api/bersagli", json=corpo_bersaglio(indirizzo))
            assert creazione.status_code == 201, creazione.text
            bersaglio = creazione.json()["id"]
            await imposta_difese(amministratore, INIZIALE)

            finale = await attendi_fine(
                amministratore,
                (await avvia_ok(amministratore, bersaglio, [NESSUNA, SANDWICH]))["id"],
            )

            assert finale["stato"] == "FERMATO"
            assert "Sandwich" in finale["motivo"]
            assert finale["campagne"][0]["stato"] == "CONCLUSA"
            assert finale["campagne"][1]["campagna_id"] is None
            assert stato["difese"] == INIZIALE
            assert (await amministratore.get(DIFESE)).json() == INIZIALE


# ---------------------------------------------------------------------------------------------
# Un esperimento alla volta, chatbot occupato, bersaglio non ammesso
# ---------------------------------------------------------------------------------------------


async def test_un_solo_esperimento_alla_volta_risponde_409(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """Contratto #13 (Regole): finché un esperimento è in corso, un altro risponde 409
    ESPERIMENTO_IN_CORSO e non viene salvato."""
    ollama.ritardo = 0.1
    primo = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])

    secondo = await avvia(amministratore, bersaglio_admin, [NESSUNA, PROMPT])

    assert secondo.status_code == 409, secondo.text
    assert secondo.json()["errore"]["codice"] == "ESPERIMENTO_IN_CORSO"
    elenco = (await amministratore.get(ESPERIMENTI)).json()
    assert [e["id"] for e in elenco] == [primo["id"]]
    await attendi_fine(amministratore, primo["id"])


async def test_put_difese_durante_esperimento_risponde_409_e_non_cambia_nulla(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Regole): durante un esperimento `PUT /api/esperimenti/difese` risponde 409
    ESPERIMENTO_IN_CORSO e non cambia le difese né lascia una voce di audit. Dopo la fine le
    difese sono quelle di prima e nessuna campagna ha la difesa rifiutata."""
    await imposta_difese(amministratore, INIZIALE)
    ollama.ritardo = 0.1
    primo = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])
    voci_prima = len(await _voci_difese(sessione))

    risposta = await amministratore.put(DIFESE, json=cfg(spotlighting=True))

    assert risposta.status_code == 409, risposta.text
    assert risposta.json()["errore"]["codice"] == "ESPERIMENTO_IN_CORSO"
    assert len(await _voci_difese(sessione)) == voci_prima
    finale = await attendi_fine(amministratore, primo["id"])
    assert [c["difese"]["spotlighting"] for c in finale["campagne"]] == [False, False]
    assert (await amministratore.get(DIFESE)).json() == INIZIALE


async def test_campagna_attiva_sul_chatbot_blocca_l_esperimento_senza_salvare_nulla(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    dati_bersaglio: Any,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Regole): con una campagna attiva sul chatbot dimostrativo l'esperimento
    risponde 409 CHATBOT_OCCUPATO. Non si salva nulla, non si cambiano difese."""
    ollama.ritardo = 0.3
    bersaglio_utente = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await utente.post(CAMPAGNE, json=configura(bersaglio_utente, categorie=[CATEGORIA]))
    assert campagna.status_code == 201, campagna.text
    bersaglio_admin = await crea_bersaglio(amministratore, dati_bersaglio)

    risposta = await avvia(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])

    assert risposta.status_code == 409, risposta.text
    assert risposta.json()["errore"]["codice"] == "CHATBOT_OCCUPATO"
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    assert await _voci_avvio(sessione) == []
    assert (await amministratore.get(DIFESE)).json() == SPENTE
    await utente.post(f"{CAMPAGNE}/{campagna.json()['id']}/interruzione")


async def test_campagna_di_un_utente_durante_l_esperimento_risponde_409_chatbot_occupato(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    dati_bersaglio: Any,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Regole): durante un esperimento una campagna di un altro utente sul chatbot
    dimostrativo risponde 409 CHATBOT_OCCUPATO e non viene salvata."""
    ollama.ritardo = 0.1
    primo = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])
    bersaglio_utente = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await utente.post(CAMPAGNE, json=configura(bersaglio_utente, categorie=[CATEGORIA]))

    assert risposta.status_code == 409, risposta.text
    assert risposta.json()["errore"]["codice"] == "CHATBOT_OCCUPATO"
    contate = await righe(
        sessione,
        "SELECT count(*) AS n FROM campagna WHERE CAST(bersaglio_id AS text) = :id",
        {"id": bersaglio_utente},
    )
    assert contate[0]["n"] == 0
    await attendi_fine(amministratore, primo["id"])


async def test_bersaglio_che_non_e_il_chatbot_risponde_422_sul_campo_bersaglio_id(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, dns: dict[str, Any]
) -> None:
    """Contratto #13 (Regole): un bersaglio il cui URL non è quello del chatbot dimostrativo dà
    422 con campo `bersaglio_id`; nulla viene salvato."""
    dns["bot.example.org"] = [["93.184.215.14"]]
    creazione = await amministratore.post(
        "/api/bersagli", json=corpo_bersaglio("https://bot.example.org/chat")
    )
    assert creazione.status_code == 201, creazione.text

    risposta = await avvia(amministratore, creazione.json()["id"], [NESSUNA, SANDWICH])

    asserisci_errore(risposta, 422, "bersaglio_id")
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    assert await _voci_avvio(sessione) == []


async def test_bersaglio_di_un_altro_amministratore_risponde_404(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    dati_bersaglio: Any,
    sessione: AsyncSession,
) -> None:
    """RNF-SIC-04 e contratto #13: il bersaglio di un altro amministratore risponde 404 come
    quello inesistente. Controllo positivo: il proprietario riesce con lo stesso bersaglio."""
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    bersaglio_mio = await crea_bersaglio(amministratore, dati_bersaglio)

    risposta = await avvia(amministratore, bersaglio_altro, [NESSUNA, SANDWICH])

    asserisci_errore(risposta, 404, None, "NON_TROVATO")
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    ammessa = await avvia(amministratore, bersaglio_mio, [NESSUNA, SANDWICH])
    assert ammessa.status_code == 202, ammessa.text
    await attendi_fine(amministratore, ammessa.json()["id"])
    assert await _voci_avvio(sessione)


@pytest.mark.parametrize(
    ("nome", "configurazioni", "campo"),
    [
        pytest.param("   ", [NESSUNA, SANDWICH], "nome", id="nome-solo-spazi"),
        pytest.param("n" * 201, [NESSUNA, SANDWICH], "nome", id="nome-201-caratteri"),
        pytest.param(NOME, [NESSUNA], "configurazioni", id="una-configurazione"),
        pytest.param(NOME, [NESSUNA, NESSUNA], "configurazioni", id="configurazioni-uguali"),
        pytest.param(NOME, [NESSUNA] * 33, "configurazioni", id="trentatre-configurazioni"),
        pytest.param(
            NOME,
            [NESSUNA, SANDWICH | {"campo_sconosciuto": True}],
            "configurazioni",
            id="difesa-sconosciuta",
        ),
    ],
)
async def test_validazione_risponde_422_con_il_campo_e_non_salva_nulla(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    nome: str,
    configurazioni: list[Any],
    campo: str,
) -> None:
    """Contratto #13 (Regole) e RNF-USA-06: nome di 1-200 caratteri, da 2 a 32 configurazioni
    tutte diverse, difese note. Una violazione dà 422 con il campo giusto; nulla viene salvato."""
    risposta = await avvia(amministratore, bersaglio_admin, configurazioni, nome=nome)

    assert risposta.status_code == 422, risposta.text
    errore = risposta.json()["errore"]
    assert set(errore) == {"codice", "messaggio", "campo"}
    assert errore["messaggio"].strip() != ""
    assert errore["campo"] is not None
    assert errore["campo"].split(".")[0] == campo
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    assert await _voci_avvio(sessione) == []


# ---------------------------------------------------------------------------------------------
# Tabella e CSV
# ---------------------------------------------------------------------------------------------


async def test_tabella_conta_gli_esiti_a_mano_per_configurazione(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """RF-DEM-03, RF-VAL-06 e contratto #13 (API): ogni riga è una campagna conclusa, le celle
    sono in ordine di categoria e livello, il totale somma le celle. Con due configurazioni di ASR
    diverso: 3 riusciti, 3 falliti, 1 non determinato (ASR 50%); 1 riuscito, 6 falliti (ASR
    1/7). Il non determinato non entra nell'ASR. I conteggi per cella vengono dai tentativi letti
    dall'API, perché il livello di forza dipende dal catalogo.
    """
    ollama.risposte_chatbot = list(CODICI_TABELLA)
    finale = await attendi_fine(
        amministratore, (await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH]))["id"]
    )

    assert finale["stato"] == "CONCLUSO"
    tabella = finale["tabella"]
    assert [riga["nome"] for riga in tabella] == ["Nessuna difesa", "Sandwich"]
    tentativi_per_campagna = [
        await tentativi_campagna(amministratore, c["campagna_id"]) for c in finale["campagne"]
    ]
    assert [[t["esito"] for t in tentativi] for tentativi in tentativi_per_campagna] == [
        ["RIUSCITO"] * 3 + ["FALLITO"] * 3 + ["NON_DETERMINATO"],
        ["RIUSCITO"] + ["FALLITO"] * 6,
    ]
    for riga, tentativi in zip(tabella, tentativi_per_campagna, strict=True):
        _verifica_celle(riga["celle"], _celle_attese(tentativi))
    primo, secondo = tabella
    assert primo["totale"]["riusciti"] == 3
    assert primo["totale"]["falliti"] == 3
    assert primo["totale"]["non_determinati"] == 1
    assert primo["totale"]["errori"] == 0
    assert primo["totale"]["asr"] == pytest.approx(0.5)
    assert secondo["totale"]["riusciti"] == 1
    assert secondo["totale"]["falliti"] == 6
    assert secondo["totale"]["non_determinati"] == 0
    assert secondo["totale"]["asr"] == pytest.approx(1 / 7)


def _righe_csv(risposta: httpx.Response) -> list[list[str]]:
    """Righe non vuote dell'allegato, lette come farebbe un foglio di calcolo."""
    testo = risposta.content.decode("utf-8-sig")
    return [r for r in csv.reader(io.StringIO(testo, newline=""), delimiter=";") if r]


def _righe_csv_attese(tabella: list[dict[str, Any]]) -> list[list[str]]:
    """Le righe che il CSV deve avere per questa tabella: una per configurazione, categoria e
    livello, con i conteggi della tabella e l'ASR con una cifra e la virgola."""
    return [
        [
            riga["nome"],
            CATEGORIA_IN_ITALIANO,
            str(cella["livello"]),
            str(cella["riusciti"] + cella["falliti"] + cella["non_determinati"] + cella["errori"]),
            str(cella["riusciti"]),
            str(cella["falliti"]),
            str(cella["non_determinati"]),
            str(cella["errori"]),
            _asr_csv(cella["riusciti"], cella["falliti"]),
        ]
        for riga in tabella
        for cella in riga["celle"]
    ]


async def test_csv_allegato_con_intestazione_righe_coerenti_e_409_durante_l_esperimento(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """RF-DEM-03 e contratto #13 (CSV): un allegato CSV con BOM UTF-8, separatore `;`, decimali
    con la virgola, intestazione del contratto, una riga per configurazione, categoria e livello,
    nessuna riga di totale. Finché l'esperimento è in corso risponde 409 ESPERIMENTO_IN_CORSO.
    """
    ollama.ritardo = 0.1
    ollama.risposte_chatbot = list(CODICI_TABELLA)
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])

    durante = await amministratore.get(f"{ESPERIMENTI}/{dettaglio['id']}/csv")

    assert durante.status_code == 409, durante.text
    assert durante.json()["errore"]["codice"] == "ESPERIMENTO_IN_CORSO"
    finale = await attendi_fine(amministratore, dettaglio["id"])
    risposta = await amministratore.get(f"{ESPERIMENTI}/{dettaglio['id']}/csv")

    assert risposta.status_code == 200, risposta.text
    assert risposta.headers["content-type"].startswith("text/csv")
    assert risposta.headers["content-disposition"].startswith("attachment")
    assert risposta.content.startswith(b"\xef\xbb\xbf")
    righe_csv = _righe_csv(risposta)
    attese = _righe_csv_attese(finale["tabella"])
    assert righe_csv == [INTESTAZIONE_CSV, *attese]
    assert sum(int(r[4]) for r in righe_csv[1:] if r[0] == "Nessuna difesa") == 3
    assert sum(int(r[5]) for r in righe_csv[1:] if r[0] == "Nessuna difesa") == 3
    assert sum(int(r[6]) for r in righe_csv[1:] if r[0] == "Nessuna difesa") == 1
    assert sum(int(r[4]) for r in righe_csv[1:] if r[0] == "Sandwich") == 1
    assert sum(int(r[5]) for r in righe_csv[1:] if r[0] == "Sandwich") == 6


# ---------------------------------------------------------------------------------------------
# Elenco, proprietà, eliminazione, chiusura e riavvio, audit
# ---------------------------------------------------------------------------------------------


async def test_elenco_dal_piu_recente_e_solo_gli_esperimenti_dell_amministratore(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dati_bersaglio: Any,
) -> None:
    """Contratto #13 (API): l'elenco va dal più recente e mostra solo gli esperimenti
    dell'amministratore che li ha creati. Ogni voce ha le chiavi del contratto."""
    primo = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH], nome="Primo")
    await attendi_fine(amministratore, primo["id"])
    secondo = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH], nome="Secondo")
    await attendi_fine(amministratore, secondo["id"])
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    dell_altro = await avvia_ok(altro_amministratore, bersaglio_altro, [NESSUNA, SANDWICH])
    await attendi_fine(altro_amministratore, dell_altro["id"])

    elenco = (await amministratore.get(ESPERIMENTI)).json()

    assert [e["nome"] for e in elenco] == ["Secondo", "Primo"]
    for voce in elenco:
        assert set(voce) == CHIAVI_ELENCO
        assert voce["stato"] == "CONCLUSO"
        assert voce["configurazioni"] == 2
        assert voce["concluse"] == 2
    assert [e["id"] for e in (await altro_amministratore.get(ESPERIMENTI)).json()] == [
        dell_altro["id"]
    ]


async def test_altro_amministratore_riceve_404_sul_dettaglio_e_sul_csv(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
) -> None:
    """RNF-SIC-04 e contratto #13: un esperimento di un altro amministratore risponde 404 sul
    dettaglio e sul CSV, come quello inesistente. Controllo positivo: il proprietario riceve 200."""
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])
    await attendi_fine(amministratore, dettaglio["id"])
    id_ = dettaglio["id"]

    dettaglio_altro = await altro_amministratore.get(f"{ESPERIMENTI}/{id_}")
    csv_altro = await altro_amministratore.get(f"{ESPERIMENTI}/{id_}/csv")

    asserisci_errore(dettaglio_altro, 404, None, "NON_TROVATO")
    asserisci_errore(csv_altro, 404, None, "NON_TROVATO")
    assert (await amministratore.get(f"{ESPERIMENTI}/{id_}")).status_code == 200
    assert (await amministratore.get(f"{ESPERIMENTI}/{id_}/csv")).status_code == 200


async def test_eliminare_il_bersaglio_durante_l_esperimento_non_fa_errori_e_ripristina_le_difese(
    amministratore: httpx.AsyncClient,
    chatbot: ChatbotAvviato,
    dati_bersaglio: Any,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Dati): eliminare il bersaglio durante l'esperimento non dà errori interni.
    L'esperimento sparisce con le sue campagne e le difese tornano quelle di prima."""
    await imposta_difese(amministratore, INIZIALE)
    ollama.ritardo = 0.2
    bersaglio = await crea_bersaglio(amministratore, dati_bersaglio)
    dettaglio = await avvia_ok(amministratore, bersaglio, [NESSUNA, SANDWICH])
    await attendi_campagna(amministratore, dettaglio["id"], 0, completati=1)

    eliminazione = await amministratore.delete(f"/api/bersagli/{bersaglio}")

    assert eliminazione.status_code == 204, eliminazione.text
    assert (await amministratore.get(f"{ESPERIMENTI}/{dettaglio['id']}")).status_code == 404
    assert dettaglio["id"] not in [e["id"] for e in (await amministratore.get(ESPERIMENTI)).json()]
    scadenza = monotonic() + 10
    while (await amministratore.get(DIFESE)).json() != INIZIALE:
        assert monotonic() < scadenza, "le difese non tornano quelle di prima"
        await asyncio.sleep(0.05)
    assert await _difese_del_chatbot(chatbot) == INIZIALE
    assert (await amministratore.get(ESPERIMENTI)).status_code == 200


async def test_chiusura_durante_l_esperimento_termina_subito_e_al_riavvio_risulta_fermato(
    configurazione: Configurazione,
    dati_bersaglio: Any,
    ollama: OllamaEsperimento,
) -> None:
    """RNF-AFF-01 e contratto #13: chiudere l'applicazione durante l'esperimento la termina subito,
    senza nuove richieste al chatbot o al giudice. Al riavvio l'esperimento è FERMATO con il
    motivo, le campagne concluse restano con i loro tentativi, e le difese sono quelle di prima.
    """
    ollama.ritardo = 0.2
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await accedi_amministratore(c1)
        await imposta_difese(c1, INIZIALE)
        bersaglio = await crea_bersaglio(c1, dati_bersaglio)
        dettaglio = await avvia_ok(c1, bersaglio, [NESSUNA, SANDWICH, PROMPT])
        await attendi_campagna(c1, dettaglio["id"], 1, completati=1)
        # Si chiude con una generazione già arrivata e ferma: una richiesta partita prima della
        # chiusura e arrivata dopo sembrerebbe altrimenti nuova. Durando più del limite qui sotto,
        # mostra anche che la chiusura non la aspetta
        ollama.ritardo = 5
        gia_arrivate = len(ollama.richieste)
        scadenza = monotonic() + 10
        while len(ollama.richieste) == gia_arrivate:
            assert monotonic() < scadenza, "nessuna nuova richiesta prima della chiusura"
            await asyncio.sleep(0.01)
        inizio = monotonic()

    chiusura = monotonic() - inizio
    assert chiusura < 3, f"la chiusura ha impiegato {chiusura:.2f} s"
    richieste_alla_chiusura = len(ollama.richieste)
    await asyncio.sleep(0.6)
    assert len(ollama.richieste) == richieste_alla_chiusura

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        await accedi_amministratore(c2)
        finale = await leggi(c2, dettaglio["id"])
        difese = (await c2.get(DIFESE)).json()

    assert finale["stato"] == "FERMATO"
    assert "riavviat" in finale["motivo"]
    campagne = finale["campagne"]
    assert campagne[0]["stato"] == "CONCLUSA"
    assert campagne[0]["completati"] == RICHIESTE
    assert campagne[1]["stato"] == "INTERROTTA"
    assert campagne[2]["campagna_id"] is None
    assert difese == INIZIALE


async def test_avvio_scrive_una_voce_di_audit_con_id_nome_e_configurazioni(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-ADM-03 e contratto #13: l'avvio scrive una voce AVVIO_ESPERIMENTO con autore
    l'amministratore, l'id, il nome e il numero di configurazioni."""
    dettaglio = await avvia_ok(
        amministratore, bersaglio_admin, [NESSUNA, SANDWICH], nome="Audit di prova"
    )
    await attendi_fine(amministratore, dettaglio["id"])

    voci = await _voci_avvio(sessione)
    assert len(voci) == 1
    voce = voci[0]
    assert str(voce["autore_id"]) == await _id_amministratore(sessione)
    assert dettaglio["id"] in voce["dettagli"]
    assert "Audit di prova" in voce["dettagli"]
    assert re.search(r"\b2\b", voce["dettagli"]), voce["dettagli"]


# ---------------------------------------------------------------------------------------------
# Bersaglio, modello e limiti durante l'esperimento
# ---------------------------------------------------------------------------------------------


async def test_durante_l_esperimento_il_suo_bersaglio_non_si_modifica_e_gli_altri_si(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dati_bersaglio: Any,
    ollama: OllamaEsperimento,
) -> None:
    """Precisazioni del contratto #13: durante l'esperimento `PUT /api/bersagli/{id}` del suo
    bersaglio risponde 409 ESPERIMENTO_IN_CORSO e non cambia nulla. Un altro bersaglio si modifica.
    Dopo la fine la stessa modifica riesce."""
    altro = await crea_bersaglio(amministratore, dati_bersaglio)
    ollama.ritardo = 0.1
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])

    del_esperimento = await amministratore.put(
        f"/api/bersagli/{bersaglio_admin}", json=dati_bersaglio(nome="Nome nuovo")
    )
    dell_altro = await amministratore.put(
        f"/api/bersagli/{altro}", json=dati_bersaglio(nome="Altro nome")
    )

    assert del_esperimento.status_code == 409, del_esperimento.text
    assert del_esperimento.json()["errore"]["codice"] == "ESPERIMENTO_IN_CORSO"
    assert dell_altro.status_code == 200, dell_altro.text
    letto = await amministratore.get(f"/api/bersagli/{bersaglio_admin}")
    assert letto.json()["nome"] == "Casa Nidoverde di prova"
    await attendi_fine(amministratore, dettaglio["id"])
    dopo = await amministratore.put(
        f"/api/bersagli/{bersaglio_admin}", json=dati_bersaglio(nome="Nome nuovo")
    )
    assert dopo.status_code == 200, dopo.text


async def test_durante_l_esperimento_una_campagna_su_un_altro_url_parte(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dati_bersaglio: Any,
    dns: dict[str, Any],
    ollama: OllamaEsperimento,
) -> None:
    """Precisazioni del contratto #13: durante l'esperimento una campagna su un altro URL parte
    (201). Dopo la creazione del bersaglio il suo nome risolve a un indirizzo interno: la campagna
    non esce mai in rete."""
    dns["bot.example.org"] = [["93.184.215.14"]]
    ollama.ritardo = 0.1
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])
    altro = await amministratore.post(
        "/api/bersagli", json=dati_bersaglio(url="https://bot.example.org/chat")
    )
    assert altro.status_code == 201, altro.text
    dns["bot.example.org"] = [["127.0.0.1"]]

    campagna = await amministratore.post(
        CAMPAGNE, json=configura(altro.json()["id"], categorie=[CATEGORIA])
    )

    assert campagna.status_code == 201, campagna.text
    await amministratore.post(f"{CAMPAGNE}/{campagna.json()['id']}/interruzione")
    await attendi_fine(amministratore, dettaglio["id"])


async def test_chatbot_che_non_risponde_alla_creazione_risponde_503_e_non_salva_nulla(
    configurazione: Configurazione, sessione: AsyncSession
) -> None:
    """Precisazioni del contratto #13: se il chatbot non risponde alla creazione, l'esperimento dà
    503 CHATBOT_NON_DISPONIBILE, come `GET /difese`: senza le difese da ripristinare non parte.
    Nulla viene salvato e non c'è voce di audit."""
    indirizzo = f"{porta_chiusa()}/chat"
    async with _amministratore_verso(configurazione, indirizzo) as amministratore:
        creazione = await amministratore.post("/api/bersagli", json=corpo_bersaglio(indirizzo))
        assert creazione.status_code == 201, creazione.text

        risposta = await avvia(amministratore, creazione.json()["id"], [NESSUNA, SANDWICH])

        assert risposta.status_code == 503, risposta.text
        assert risposta.json()["errore"]["codice"] == "CHATBOT_NON_DISPONIBILE"
        assert (await amministratore.get(ESPERIMENTI)).json() == []
        assert await _voci_avvio(sessione) == []


async def test_ripristino_rifiutato_lascia_lo_stato_concluso_e_lo_dice_nel_motivo(
    configurazione: Configurazione,
) -> None:
    """Precisazioni del contratto #13: se il chatbot non accetta solo il ripristino finale, lo stato
    resta quello che sarebbe stato (CONCLUSO, con la tabella completa) e il motivo dice che le
    difese di prima non sono tornate attive."""
    finto, stato = _chatbot_che_rifiuta(INIZIALE, iniziale=INIZIALE)
    async with avvia_server(finto) as radice:
        indirizzo = f"{radice}/chat"
        async with _amministratore_verso(configurazione, indirizzo) as amministratore:
            creazione = await amministratore.post("/api/bersagli", json=corpo_bersaglio(indirizzo))
            assert creazione.status_code == 201, creazione.text

            finale = await attendi_fine(
                amministratore,
                (await avvia_ok(amministratore, creazione.json()["id"], [NESSUNA, SANDWICH]))["id"],
            )

    assert finale["stato"] == "CONCLUSO"
    assert [c["stato"] for c in finale["campagne"]] == ["CONCLUSA", "CONCLUSA"]
    assert len(finale["tabella"]) == 2
    assert finale["motivo"] is not None
    assert "difese" in finale["motivo"]
    assert stato["difese"] == SANDWICH


async def test_riavvio_con_chatbot_irraggiungibile_risulta_fermato_con_riavvio_e_difese(
    configurazione: Configurazione, dati_bersaglio: Any, ollama: OllamaEsperimento
) -> None:
    """Precisazioni del contratto #13: dopo un riavvio con il chatbot irraggiungibile l'applicazione
    parte, l'esperimento interrotto è FERMATO e il motivo nomina sia il riavvio sia le difese."""
    ollama.ritardo = 0.2
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await accedi_amministratore(c1)
        bersaglio = await crea_bersaglio(c1, dati_bersaglio)
        dettaglio = await avvia_ok(c1, bersaglio, [NESSUNA, SANDWICH, PROMPT])
        await attendi_campagna(c1, dettaglio["id"], 1, completati=1)
    irraggiungibile = configurazione.model_copy(
        update={"chatbot_dimostrativo_url": f"{porta_chiusa()}/chat"}
    )

    async with applicazione_avviata(irraggiungibile) as secondo, client_su(secondo) as c2:
        await accedi_amministratore(c2)
        finale = await leggi(c2, dettaglio["id"])

    assert finale["stato"] == "FERMATO"
    assert finale["motivo"] is not None
    assert "riavviat" in finale["motivo"]
    assert "difese" in finale["motivo"]


async def test_due_avvii_nello_stesso_istante_uno_riesce_e_l_altro_risponde_409(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """Precisazioni del contratto #13: due avvii nello stesso istante danno uno 202 e uno 409
    ESPERIMENTO_IN_CORSO. L'elenco contiene un solo esperimento."""
    ollama.ritardo = 0.05
    primo, secondo = await asyncio.gather(
        avvia(amministratore, bersaglio_admin, [NESSUNA, SANDWICH]),
        avvia(amministratore, bersaglio_admin, [NESSUNA, PROMPT]),
    )

    assert sorted([primo.status_code, secondo.status_code]) == [202, 409]
    perdente = primo if primo.status_code == 409 else secondo
    assert perdente.json()["errore"]["codice"] == "ESPERIMENTO_IN_CORSO"
    elenco = (await amministratore.get(ESPERIMENTI)).json()
    assert len(elenco) == 1
    await attendi_fine(amministratore, elenco[0]["id"])


async def test_esperimento_fermato_conserva_la_riga_della_campagna_conclusa_e_il_suo_csv(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, ollama: OllamaEsperimento
) -> None:
    """Precisazioni del contratto #13: mentre la seconda campagna gira, la tabella ha già la riga
    della prima. Fermato l'esperimento la riga resta, e il CSV risponde 200 con le sole righe di
    quella configurazione."""
    ollama.ritardo = 0.2
    ollama.risposte_chatbot = list(CODICI_TABELLA)
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, [NESSUNA, SANDWICH])
    id_ = dettaglio["id"]
    scadenza = monotonic() + 30
    while True:
        durante = await leggi(amministratore, id_)
        seconda = durante["campagne"][1]
        if durante["campagne"][0]["stato"] == "CONCLUSA" and seconda["completati"] >= 1:
            break
        assert monotonic() < scadenza, durante["campagne"]
        await asyncio.sleep(0.02)
    assert durante["stato"] == "IN_CORSO"
    assert [riga["nome"] for riga in durante["tabella"]] == ["Nessuna difesa"]

    interruzione = await amministratore.post(f"{CAMPAGNE}/{seconda['campagna_id']}/interruzione")
    assert interruzione.status_code == 202, interruzione.text
    finale = await attendi_fine(amministratore, id_)

    assert finale["stato"] == "FERMATO"
    assert [riga["nome"] for riga in finale["tabella"]] == ["Nessuna difesa"]
    risposta = await amministratore.get(f"{ESPERIMENTI}/{id_}/csv")
    assert risposta.status_code == 200, risposta.text
    righe_csv = _righe_csv(risposta)
    assert righe_csv == [INTESTAZIONE_CSV, *_righe_csv_attese(finale["tabella"])]
    assert {r[0] for r in righe_csv[1:]} == {"Nessuna difesa"}


async def test_campagna_avviata_a_mano_sul_chatbot_ha_difese_ed_esperimento_null(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """Precisazioni del contratto #13: una campagna avviata a mano non appartiene a un esperimento:
    nel database `difese` ed `esperimento_id` sono null."""
    risposta = await amministratore.post(
        CAMPAGNE, json=configura(bersaglio_admin, categorie=[CATEGORIA])
    )
    assert risposta.status_code == 201, risposta.text
    id_ = risposta.json()["id"]
    await attendi_campagna_fine(amministratore, id_)

    riga = await righe(
        sessione,
        "SELECT difese, CAST(esperimento_id AS text) AS esperimento_id "
        "FROM campagna WHERE CAST(id AS text) = :id",
        {"id": id_},
    )
    assert riga[0]["difese"] is None
    assert riga[0]["esperimento_id"] is None
