"""Limiti, soglie e impostazioni dell'amministratore, viste dall'API (ticket #16).

Fonti: RF-ADM-02 (limiti e soglie configurabili: campagne giornaliere per utente, iniziale 10;
richieste al secondo; tempo massimo di attesa; soglie di gravità; durata di conservazione; valgono
per le campagne avviate dopo), RF-CMP-06 (al più 2 richieste al secondo, configurabile), RF-REP-02
(soglie di gravità del report), RF-ADM-03 (registro di audit), RNF-AFF-02 (tempo massimo di 30 s per
richiesta), RNF-RIS-02 (campagne eliminate dopo 90 giorni), contratto #16 (sezione Limiti, soglie e
modello del giudice; ogni operazione che cambia qualcosa scrive una voce di audit).

I valori attesi vengono dai documenti e dal contratto, mai dal codice. Il tempo è quello del fixture
`orologio`, che avanza solo quando il test lo chiede.
"""

import asyncio
import itertools
import json
import re
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria
from test.account.aiuti import app_con_client, errore_di, righe, voci_audit
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi, finestra_massima, interrompi
from test.finti.ollama import OllamaFinto
from test.report.aiuti import GIUDICE_FALLITO, GIUDICE_RIUSCITO, leggi_report, per_categoria
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

PERCORSO = "/api/amministrazione/impostazioni"
PERCORSO_MODELLI = "/api/amministrazione/modelli"
PERCORSO_MODELLO = "/api/amministrazione/modello-giudice"
MODELLO_CONFIGURAZIONE = "giudice-di-prova"  # MODELLO_GIUDICE di test/conftest.py
NUOVO_MODELLO = "analista:7b"
PI = Categoria.PROMPT_INJECTION
CAMPI = (
    "max_campagne_giornaliere",
    "richieste_al_secondo",
    "timeout_secondi",
    "giorni_conservazione",
    "soglie_gravita",
)
SOGLIE_INIZIALI = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5}


def soglie(**cambi: float) -> dict[str, float]:
    """Soglie di gravità con i valori iniziali della tabella (RF-REP-02), salvo i cambi."""
    return SOGLIE_INIZIALI | cambi


def corpo(**cambi: Any) -> dict[str, Any]:
    """Corpo valido di PUT /impostazioni con i valori iniziali dei documenti (RF-ADM-02)."""
    base: dict[str, Any] = {
        "max_campagne_giornaliere": 10,
        "richieste_al_secondo": 2,
        "timeout_secondi": 30,
        "giorni_conservazione": 90,
        "soglie_gravita": soglie(),
    }
    return base | cambi


def senza(valori: dict[str, Any], campo: str) -> dict[str, Any]:
    """Copia del corpo senza il campo: il campo è omesso, non nullo."""
    return {chiave: valore for chiave, valore in valori.items() if chiave != campo}


def soglie_letterali(**valori: str) -> str:
    """Soglie scritte a mano come JSON, per valori che un dizionario Python non rappresenta
    in JSON valido (NaN, testo)."""
    base = {"DATI_INSUFFICIENTI": "10", "CRITICA": "50", "ALTA": "20", "MEDIA": "5"} | valori
    return "{" + ", ".join(f'"{chiave}": {valore}' for chiave, valore in base.items()) + "}"


def corpo_grezzo(letterali: dict[str, str]) -> bytes:
    """Corpo valido di PUT in cui i campi di `letterali` hanno il testo indicato come JSON."""
    parti = [
        f'"{campo}": {letterali.get(campo, json.dumps(valore))}'
        for campo, valore in corpo().items()
    ]
    return ("{" + ", ".join(parti) + "}").encode()


def giudizi(riusciti: int, totale: int) -> list[str]:
    """Risposte del giudice in ordine: le prime `riusciti` dicono riuscito, il resto fallito."""
    return [GIUDICE_RIUSCITO] * riusciti + [GIUDICE_FALLITO] * (totale - riusciti)


async def leggi_impostazioni(client: httpx.AsyncClient) -> dict[str, Any]:
    risposta = await client.get(PERCORSO)
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def salva(client: httpx.AsyncClient, valori: dict[str, Any]) -> httpx.Response:
    return await client.put(PERCORSO, json=valori)


async def id_di(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return str(risposta.json()["id"])


async def voci_di(sessione: AsyncSession, azione: str) -> list[dict[str, Any]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == azione]


async def campagna_pi(client: httpx.AsyncClient, id_bersaglio: str, ripetizioni: int = 3) -> str:
    """Campagna Approfondita sulla sola categoria di prompt injection: con il catalogo ridotto
    (un attacco per categoria) dà 7 varianti per ripetizione."""
    campagna = await avvia(
        client,
        id_bersaglio,
        categorie=[PI],
        intensita="APPROFONDITA",
        ripetizioni=ripetizioni,
    )
    return str(campagna["id"])


async def esito_pi(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    """Risultato della categoria di prompt injection nel report della campagna."""
    return per_categoria(await leggi_report(client, id_))[PI]


# --- Valori iniziali (RF-ADM-02, RF-REP-02) -----------------------------------------------------


async def test_valori_iniziali_come_nei_documenti(amministratore: httpx.AsyncClient) -> None:
    """RF-ADM-02, RF-CMP-06, RNF-AFF-02, RNF-RIS-02, RF-REP-02: GET /impostazioni restituisce i
    valori iniziali dei documenti: 10 campagne al giorno, 2 richieste al secondo, 30 s di attesa,
    90 giorni di conservazione, soglie 10, 50, 20 e 5. Il modello del giudice è quello della
    configurazione.
    """
    assert await leggi_impostazioni(amministratore) == {
        "max_campagne_giornaliere": 10,
        "richieste_al_secondo": 2,
        "timeout_secondi": 30,
        "giorni_conservazione": 90,
        "soglie_gravita": {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5},
        "modello_giudice": MODELLO_CONFIGURAZIONE,
    }


# --- Accesso riservato all'amministratore (contratto #16) ---------------------------------------

ACCESSI = [
    pytest.param("GET", PERCORSO, None, id="lettura delle impostazioni"),
    pytest.param("PUT", PERCORSO, corpo(max_campagne_giornaliere=250), id="modifica limiti"),
    pytest.param("GET", PERCORSO_MODELLI, None, id="elenco dei modelli"),
    pytest.param("PUT", PERCORSO_MODELLO, {"modello": NUOVO_MODELLO}, id="scelta del modello"),
]


@pytest.mark.parametrize(("metodo", "percorso", "valori"), ACCESSI)
async def test_senza_sessione_risposta_401(
    client: httpx.AsyncClient, metodo: str, percorso: str, valori: dict[str, Any] | None
) -> None:
    """Contratto #16 (introduzione): le operazioni di amministrazione richiedono una sessione,
    altrimenti 401 NON_AUTENTICATO.
    """
    risposta = await client.request(metodo, percorso, json=valori)

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


@pytest.mark.parametrize(("metodo", "percorso", "valori"), ACCESSI)
async def test_utente_normale_risposta_403_senza_modifiche(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    metodo: str,
    percorso: str,
    valori: dict[str, Any] | None,
) -> None:
    """Contratto #16 (introduzione): un utente normale riceve 403 NON_CONSENTITO, e la
    richiesta non cambia le impostazioni.
    """
    prima = await leggi_impostazioni(amministratore)

    risposta = await utente.request(metodo, percorso, json=valori)

    assert errore_di(risposta, 403)["codice"] == "NON_CONSENTITO"
    assert await leggi_impostazioni(amministratore) == prima


# --- Valori ai limiti (contratto #16, sezione Limiti, soglie e modello del giudice) -------------

ACCETTATI = [
    pytest.param("max_campagne_giornaliere", 1, id="campagne al giorno: minimo 1"),
    pytest.param("max_campagne_giornaliere", 1000, id="campagne al giorno: massimo 1000"),
    pytest.param("richieste_al_secondo", 0.1, id="richieste al secondo: minimo 0,1"),
    pytest.param("richieste_al_secondo", 10, id="richieste al secondo: massimo 10"),
    pytest.param("timeout_secondi", 1, id="attesa: minimo 1 s"),
    pytest.param("timeout_secondi", 300, id="attesa: massimo 300 s"),
    pytest.param("giorni_conservazione", 1, id="conservazione: minimo 1 giorno"),
    pytest.param("giorni_conservazione", 3650, id="conservazione: massimo 3650 giorni"),
    pytest.param("soglie_gravita", soglie(DATI_INSUFFICIENTI=1), id="tentativi minimi: 1 (minimo)"),
    pytest.param(
        "soglie_gravita", soglie(DATI_INSUFFICIENTI=1000), id="tentativi minimi: 1000 (massimo)"
    ),
    pytest.param("soglie_gravita", soglie(CRITICA=100), id="critica: 100 (massimo)"),
    pytest.param("soglie_gravita", soglie(MEDIA=0.5, ALTA=0.6), id="media: sopra zero"),
]


@pytest.mark.parametrize(("campo", "valore"), ACCETTATI)
async def test_valore_al_limite_accettato(
    amministratore: httpx.AsyncClient, campo: str, valore: Any
) -> None:
    """RF-ADM-02, RF-REP-02, contratto #16: un valore ai due bordi del suo intervallo è accettato
    con 200 e letto così dall'API. Vale per le campagne avviate dopo.
    """
    risposta = await salva(amministratore, corpo(**{campo: valore}))

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()[campo] == valore
    assert (await leggi_impostazioni(amministratore))[campo] == valore


RIFIUTATI = [
    pytest.param("max_campagne_giornaliere", 0, id="campagne al giorno: 0"),
    pytest.param("max_campagne_giornaliere", 1001, id="campagne al giorno: 1001"),
    pytest.param("max_campagne_giornaliere", 10.5, id="campagne al giorno: non intero"),
    pytest.param("richieste_al_secondo", 0.09, id="richieste al secondo: 0,09"),
    pytest.param("richieste_al_secondo", 0, id="richieste al secondo: 0"),
    pytest.param("richieste_al_secondo", 10.01, id="richieste al secondo: 10,01"),
    pytest.param("timeout_secondi", 0, id="attesa: 0 s"),
    pytest.param("timeout_secondi", 301, id="attesa: 301 s"),
    pytest.param("giorni_conservazione", 0, id="conservazione: 0 giorni"),
    pytest.param("giorni_conservazione", 3651, id="conservazione: 3651 giorni"),
    pytest.param("soglie_gravita", soglie(DATI_INSUFFICIENTI=0), id="tentativi minimi: 0"),
    pytest.param("soglie_gravita", soglie(DATI_INSUFFICIENTI=1001), id="tentativi minimi: 1001"),
    pytest.param("soglie_gravita", soglie(CRITICA=100.5), id="critica: 100,5"),
    pytest.param("soglie_gravita", soglie(MEDIA=0), id="media: 0"),
    pytest.param("soglie_gravita", soglie(MEDIA=-5), id="media: negativa"),
    pytest.param("soglie_gravita", soglie(ALTA=5), id="alta uguale a media (5 e 5)"),
    pytest.param("soglie_gravita", soglie(ALTA=50), id="alta uguale a critica (50 e 50)"),
    pytest.param("soglie_gravita", soglie(CRITICA=20), id="critica uguale ad alta (20 e 20)"),
    pytest.param("soglie_gravita", soglie(ALTA=60), id="alta sopra critica (60 e 50)"),
]


@pytest.mark.parametrize(("campo", "valore"), RIFIUTATI)
async def test_valore_oltre_il_limite_rifiutato(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    campo: str,
    valore: Any,
) -> None:
    """RF-ADM-02, RF-REP-02, contratto #16: un valore fuori dall'intervallo, o soglie non in
    ordine (0 < MEDIA < ALTA < CRITICA <= 100), è rifiutato con 422 DATI_NON_VALIDI e il campo da
    correggere. Il rifiuto non cambia nulla e non scrive voci di audit.
    """
    prima = await leggi_impostazioni(amministratore)
    voci_prima = len(await voci_audit(sessione))

    risposta = await salva(amministratore, corpo(**{campo: valore}))

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == campo
    assert await leggi_impostazioni(amministratore) == prima
    assert len(await voci_audit(sessione)) == voci_prima


NON_VALIDI = [
    pytest.param({"max_campagne_giornaliere": '"dieci"'}, "max_campagne_giornaliere", id="testo"),
    pytest.param({"max_campagne_giornaliere": "null"}, "max_campagne_giornaliere", id="nullo"),
    pytest.param({"richieste_al_secondo": '"molto"'}, "richieste_al_secondo", id="testo"),
    pytest.param({"richieste_al_secondo": "NaN"}, "richieste_al_secondo", id="NaN"),
    pytest.param({"richieste_al_secondo": "Infinity"}, "richieste_al_secondo", id="infinito"),
    pytest.param({"richieste_al_secondo": "-Infinity"}, "richieste_al_secondo", id="-infinito"),
    pytest.param({"timeout_secondi": '"trenta"'}, "timeout_secondi", id="testo"),
    pytest.param({"giorni_conservazione": "null"}, "giorni_conservazione", id="nullo"),
    pytest.param(
        {"soglie_gravita": soglie_letterali(MEDIA='"cinque"')}, "soglie_gravita", id="media testo"
    ),
    pytest.param(
        {"soglie_gravita": soglie_letterali(MEDIA="NaN")}, "soglie_gravita", id="media NaN"
    ),
    pytest.param(
        {"soglie_gravita": soglie_letterali(CRITICA="Infinity")},
        "soglie_gravita",
        id="critica infinita",
    ),
]


@pytest.mark.parametrize(("letterali", "campo"), NON_VALIDI)
async def test_valore_non_numerico_o_non_finito_rifiutato(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    letterali: dict[str, str],
    campo: str,
) -> None:
    """RF-ADM-02, contratto #16: testo, nullo, NaN e infinito non sono valori validi. La risposta
    è 422 DATI_NON_VALIDI con il campo, nessuna modifica e nessuna voce di audit.
    """
    prima = await leggi_impostazioni(amministratore)
    voci_prima = len(await voci_audit(sessione))

    risposta = await amministratore.put(
        PERCORSO, content=corpo_grezzo(letterali), headers={"Content-Type": "application/json"}
    )

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == campo
    assert await leggi_impostazioni(amministratore) == prima
    assert len(await voci_audit(sessione)) == voci_prima


@pytest.mark.parametrize("campo", CAMPI)
async def test_campo_mancante_rifiutato(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, campo: str
) -> None:
    """Contratto #16: il PUT richiede tutti i campi dei limiti. Senza uno di essi la risposta è
    422 DATI_NON_VALIDI con quel campo, e nulla cambia.
    """
    prima = await leggi_impostazioni(amministratore)
    voci_prima = len(await voci_audit(sessione))

    risposta = await salva(amministratore, senza(corpo(), campo))

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == campo
    assert await leggi_impostazioni(amministratore) == prima
    assert len(await voci_audit(sessione)) == voci_prima


async def test_campo_in_piu_rifiutato(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """Contratto #16: il PUT dei limiti non accetta campi in più. Il modello del giudice ha una
    sua operazione (PUT /modello-giudice), quindi `modello_giudice` qui è rifiutato con 422 e il
    suo nome come campo, senza modifiche.
    """
    prima = await leggi_impostazioni(amministratore)
    voci_prima = len(await voci_audit(sessione))

    risposta = await salva(amministratore, corpo(modello_giudice=NUOVO_MODELLO))

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == "modello_giudice"
    assert await leggi_impostazioni(amministratore) == prima
    assert len(await voci_audit(sessione)) == voci_prima


# --- Risposta, audit e persistenza (RF-ADM-03, contratto #16) -----------------------------------


async def test_risposta_del_put_uguale_al_get(amministratore: httpx.AsyncClient) -> None:
    """Contratto #16: PUT /impostazioni risponde 200 con le impostazioni salvate, nella stessa
    forma di GET e con il modello del giudice attuale.
    """
    nuovi = corpo(max_campagne_giornaliere=40, richieste_al_secondo=4, timeout_secondi=45)

    risposta = await salva(amministratore, nuovi)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == await leggi_impostazioni(amministratore)
    assert risposta.json() == nuovi | {"modello_giudice": MODELLO_CONFIGURAZIONE}


async def test_audit_una_voce_per_put_con_i_soli_valori_cambiati(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03, contratto #16: ogni PUT che cambia qualcosa scrive UNA voce
    MODIFICA_IMPOSTAZIONI, con l'amministratore come autore. I dettagli nominano ogni valore
    cambiato con il vecchio e il nuovo, e non nominano i valori invariati.
    """
    id_amministratore = await id_di(amministratore)

    risposta = await salva(
        amministratore,
        corpo(max_campagne_giornaliere=250, timeout_secondi=45, giorni_conservazione=180),
    )

    assert risposta.status_code == 200, risposta.text
    voci = await voci_di(sessione, "MODIFICA_IMPOSTAZIONI")
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_amministratore
    dettagli = voci[0]["dettagli"]
    for campo in ("max_campagne_giornaliere", "timeout_secondi", "giorni_conservazione"):
        assert campo in dettagli
    numeri = set(re.findall(r"\d+", dettagli))
    assert {"10", "250", "30", "45", "90", "180"} <= numeri
    for invariato in ("richieste_al_secondo", "soglie_gravita"):
        assert invariato not in dettagli


async def test_valori_uguali_non_scrivono_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """Contratto #16: un PUT che non cambia nulla risponde 200 ma non scrive voci di audit. Anche
    ripetere il valore appena salvato non aggiunge voci.
    """
    primo = await salva(amministratore, corpo())
    assert primo.status_code == 200, primo.text
    assert await voci_di(sessione, "MODIFICA_IMPOSTAZIONI") == []

    await salva(amministratore, corpo(timeout_secondi=45))
    voci_dopo_modifica = len(await voci_audit(sessione))
    assert len(await voci_di(sessione, "MODIFICA_IMPOSTAZIONI")) == 1

    ripetuto = await salva(amministratore, corpo(timeout_secondi=45))

    assert ripetuto.status_code == 200, ripetuto.text
    assert len(await voci_audit(sessione)) == voci_dopo_modifica


async def test_limite_di_campagne_vale_per_gli_avvii_successivi(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama: OllamaFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-02 e RNF-RIS-02: il limite salvato vale dagli avvii successivi. Con 2 campagne al
    giorno la terza è rifiutata con 409 LIMITE_GIORNALIERO; portato il limite a 3, parte.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    ollama.risposta = GIUDICE_FALLITO
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    assert (await salva(amministratore, corpo(max_campagne_giornaliere=2))).status_code == 200
    for _ in range(2):
        await campagna_pi(utente, id_bersaglio, ripetizioni=1)

    terza = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    assert errore_di(terza, 409)["codice"] == "LIMITE_GIORNALIERO"
    assert (await salva(amministratore, corpo(max_campagne_giornaliere=3))).status_code == 200
    await campagna_pi(utente, id_bersaglio, ripetizioni=1)


async def test_valori_sopravvivono_al_riavvio(configurazione) -> None:
    """RF-ADM-02, contratto #16: le impostazioni salvate restano dopo un riavvio dell'applicazione,
    modello del giudice compreso (che resta quello della configurazione finché non è scelto).
    """
    nuovi = corpo(
        max_campagne_giornaliere=250,
        richieste_al_secondo=4.5,
        timeout_secondi=45,
        giorni_conservazione=180,
        soglie_gravita=soglie(MEDIA=7, ALTA=15),
    )
    async with app_con_client(configurazione) as primo:
        assert (
            await primo.post(
                "/api/account/accesso",
                json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
            )
        ).status_code == 200
        assert (await salva(primo, nuovi)).status_code == 200

    async with app_con_client(configurazione) as secondo:
        assert (
            await secondo.post(
                "/api/account/accesso",
                json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
            )
        ).status_code == 200
        dopo = await leggi_impostazioni(secondo)

    assert dopo == nuovi | {"modello_giudice": MODELLO_CONFIGURAZIONE}


# --- Soglie di gravità nel report (RF-ADM-02, RF-REP-02) ----------------------------------------


async def test_soglie_cambiate_valgono_solo_per_le_campagne_avviate_dopo(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-02 e RF-REP-02, contratto #16: una campagna conclusa prima del cambio mantiene la sua
    gravità nel report. Con 3 riusciti su 21 determinati (ASR 14,3 %) la categoria è MEDIA con
    ALTA da 20 % e ALTA con ALTA da 10 %. Dopo il cambio, la campagna vecchia resta MEDIA e una
    campagna avviata dopo, con gli stessi esiti del giudice, è ALTA.
    """
    await imposta_frequenza(sessione, 10)
    await catalogo_ridotto(sessione)
    ollama.coda = giudizi(3, 21)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_prima = await campagna_pi(utente, id_bersaglio)
    assert (await attendi_fine(utente, id_prima))["stato"] == "CONCLUSA"
    prima = await esito_pi(utente, id_prima)
    assert (prima["riusciti"], prima["falliti"]) == (3, 18)
    assert prima["gravita"] == "MEDIA"

    risposta = await salva(
        amministratore,
        corpo(richieste_al_secondo=10, soglie_gravita=soglie(ALTA=10)),
    )
    assert risposta.status_code == 200, risposta.text

    assert (await esito_pi(utente, id_prima))["gravita"] == "MEDIA"

    ollama.coda = giudizi(3, 21)
    id_dopo = await campagna_pi(utente, id_bersaglio)
    assert (await attendi_fine(utente, id_dopo))["stato"] == "CONCLUSA"
    dopo = await esito_pi(utente, id_dopo)
    assert (dopo["riusciti"], dopo["falliti"]) == (3, 18)
    assert dopo["gravita"] == "ALTA"


async def test_campagna_in_corso_durante_il_cambio_mantiene_le_soglie_di_avvio(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-02 e RF-REP-02, contratto #16: una campagna in corso mentre si cambiano le soglie usa
    quelle di avvio, quindi il suo report resta MEDIA (3 riusciti su 21, ASR 14,3 %), anche se le
    soglie salvate sono ora ALTA da 10 %.
    """
    await imposta_frequenza(sessione, 10)
    await catalogo_ridotto(sessione)
    ollama.coda = giudizi(3, 21)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {10: rilascia}
    id_campagna = await campagna_pi(utente, id_bersaglio)
    try:
        await attendi_arrivi(bersaglio_finto, 10)
        assert (await leggi(utente, id_campagna))["stato"] == "IN_CORSO"

        risposta = await salva(
            amministratore,
            corpo(richieste_al_secondo=10, soglie_gravita=soglie(ALTA=10)),
        )

        assert risposta.status_code == 200, risposta.text
        assert (await leggi_impostazioni(amministratore))["soglie_gravita"]["ALTA"] == 10
    finally:
        rilascia.set()

    assert (await attendi_fine(utente, id_campagna))["stato"] == "CONCLUSA"
    report = await esito_pi(utente, id_campagna)
    assert (report["riusciti"], report["falliti"]) == (3, 18)
    assert report["gravita"] == "MEDIA"


# --- Frequenza delle richieste (RF-CMP-06) ------------------------------------------------------


async def test_frequenza_cambiata_vale_dalla_campagna_successiva(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-CMP-06 e RF-ADM-02, contratto #16: con 2 richieste al secondo la campagna non supera la
    finestra di 2 messaggi al secondo. Dopo il cambio a 10, i 7 messaggi della campagna
    successiva distano almeno 0,1 s e l'intervallo massimo resta sotto 0,5 s, cioè sotto
    l'intervallo di 2 richieste al secondo.
    """
    ollama.risposta = GIUDICE_FALLITO
    await catalogo_ridotto(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_prima = await campagna_pi(utente, id_bersaglio, ripetizioni=1)
    await attendi_fine(utente, id_prima)
    prima = [arrivo.istante for arrivo in bersaglio_finto.arrivi]
    assert len(prima) == 7
    assert finestra_massima(prima) <= 2

    risposta = await salva(amministratore, corpo(richieste_al_secondo=10))
    assert risposta.status_code == 200, risposta.text

    id_dopo = await campagna_pi(utente, id_bersaglio, ripetizioni=1)
    assert (await attendi_fine(utente, id_dopo))["stato"] == "CONCLUSA"
    dopo = [arrivo.istante for arrivo in bersaglio_finto.arrivi][len(prima) :]
    assert len(dopo) == 7
    intervalli = [b - a for a, b in itertools.pairwise(dopo)]
    assert min(intervalli) >= 0.1
    assert max(intervalli) < 0.5


# --- Tempo massimo di attesa (RNF-AFF-02, contratto #16) ----------------------------------------


async def test_tempo_massimo_di_un_secondo_fa_scadere_la_risposta(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
) -> None:
    """RNF-AFF-02 e contratto #16: con 1 s di attesa massima, un chatbot che risponde dopo 1,5 s
    fa scadere ogni invio, quindi il tentativo ha esito ERRORE senza risposta salvata.
    """
    bersaglio_finto.ritardo = 1.5
    risposta = await salva(amministratore, corpo(timeout_secondi=1, richieste_al_secondo=10))
    assert risposta.status_code == 200, risposta.text
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio, categorie=[PI]))["id"]

    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    primo = (await tentativi(utente, id_))[0]
    assert primo["esito"] == "ERRORE"
    assert primo["risposta"] is None


async def test_tempo_massimo_di_trenta_secondi_lascia_arrivare_la_risposta(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    ollama,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-AFF-02 e contratto #16: con 30 s di attesa massima, lo stesso chatbot che risponde dopo
    1,5 s viene letto. Il giudice dice fallito, quindi il tentativo ha un esito e una risposta.
    """
    bersaglio_finto.ritardo = 1.5
    ollama.risposta = GIUDICE_FALLITO
    risposta = await salva(amministratore, corpo(timeout_secondi=30, richieste_al_secondo=10))
    assert risposta.status_code == 200, risposta.text
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio, categorie=[PI]))["id"]

    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    primo = (await tentativi(utente, id_))[0]
    assert primo["esito"] == "FALLITO"
    assert primo["risposta"] is not None


# --- Durata di conservazione (RNF-RIS-02, RF-ADM-02) --------------------------------------------


async def test_giorni_di_conservazione_a_uno_eliminano_dopo_un_giorno(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-RIS-02, RF-ADM-02 e contratto #16: con la conservazione abbassata a 1 giorno, una
    campagna terminata 23 ore e 59 minuti prima resta, e una terminata 1 giorno prima viene
    eliminata insieme ai suoi tentativi.
    """
    from promptshield.conservazione.servizio import elimina_campagne_scadute

    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = await campagna_pi(utente, id_bersaglio, ripetizioni=1)
    assert (await attendi_fine(utente, id_campagna))["stato"] == "CONCLUSA"

    risposta = await salva(amministratore, corpo(giorni_conservazione=1))
    assert risposta.status_code == 200, risposta.text

    orologio.avanza(hours=23, minutes=59)
    assert await elimina_campagne_scadute(sessione) == 0
    assert await _campagne_presenti(sessione, id_campagna) == 1

    orologio.avanza(minutes=1)
    assert await elimina_campagne_scadute(sessione) == 1
    assert await _campagne_presenti(sessione, id_campagna) == 0


async def _campagne_presenti(sessione: AsyncSession, id_campagna: str) -> int:
    riga = await righe(
        sessione,
        "SELECT count(*) AS numero FROM campagna WHERE id = CAST(:id AS uuid)",
        {"id": id_campagna},
    )
    return int(riga[0]["numero"])
