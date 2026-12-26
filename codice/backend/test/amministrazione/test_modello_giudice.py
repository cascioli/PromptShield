"""Modello del giudice scelto dall'amministratore, visto dall'API (ticket #16).

Fonti: RF-ADM-04 (scegliere il modello del giudice tra quelli installati), RF-VAL-03 (il giudice è
un LLM locale), RNF-POR-04 (modelli configurabili; un nome senza etichetta vale ':latest', come in
Ollama), RNF-AFF-03 (ogni esito registra il modello del giudice), RNF-RIS-01 (traffico solo verso
Ollama e il bersaglio), RF-ADM-03 (registro di audit), contratto #16 (GET /modelli, PUT
/modello-giudice, 503 OLLAMA_NON_RAGGIUNGIBILE, audit SCELTA_MODELLO_GIUDICE, effetto sulle
campagne avviate dopo, sui modelli mancanti di GET /api/stato e dopo un riavvio).

Il modello della configurazione è `giudice-di-prova`; il fake Ollama registra ogni richiesta di
generazione, quindi si legge il modello con cui il giudice è stato chiamato.
"""

import asyncio
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import accedi, errore_di, voci_audit
from test.bersagli.aiuti import applicazione_avviata, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.finti.ollama import OllamaFinto
from test.finti.server import porta_chiusa
from test.report.aiuti import GIUDICE_FALLITO
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE, client_su

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

PERCORSO = "/api/amministrazione/impostazioni"
PERCORSO_MODELLI = "/api/amministrazione/modelli"
PERCORSO_MODELLO = "/api/amministrazione/modello-giudice"
MODELLO_CONFIGURAZIONE = "giudice-di-prova"  # MODELLO_GIUDICE di test/conftest.py
NUOVO_MODELLO = "analista:7b"
EMAIL_UTENTE = "utente@example.org"
ATTACCHI_PI_RIDOTTI = 7  # Approfondita con il catalogo ridotto: 7 varianti per categoria


async def scegli(client: httpx.AsyncClient, modello: str) -> httpx.Response:
    return await client.put(PERCORSO_MODELLO, json={"modello": modello})


async def leggi_impostazioni(client: httpx.AsyncClient) -> dict[str, Any]:
    risposta = await client.get(PERCORSO)
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def voci_di(sessione: AsyncSession, azione: str) -> list[dict[str, Any]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == azione]


async def id_di(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return str(risposta.json()["id"])


async def predisponi(sessione: AsyncSession, ollama: OllamaFinto) -> None:
    """Frequenza alta per non attendere, catalogo ridotto, giudice che risponde fallito, e il
    modello NUOVO_MODELLO installato accanto a quelli della configurazione."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    ollama.risposta = GIUDICE_FALLITO
    if NUOVO_MODELLO not in ollama.modelli:
        ollama.modelli.append(NUOVO_MODELLO)


async def campagna_pi(client: httpx.AsyncClient, id_bersaglio: str, ripetizioni: int = 1) -> str:
    """Campagna Approfondita sulla sola prompt injection, conclusa dal chiamante."""
    campagna = await avvia(
        client,
        id_bersaglio,
        categorie=["PROMPT_INJECTION"],
        intensita="APPROFONDITA",
        ripetizioni=ripetizioni,
    )
    return str(campagna["id"])


# --- Elenco dei modelli (RF-ADM-04) -------------------------------------------------------------


async def test_modelli_installati_in_ordine_alfabetico(
    amministratore: httpx.AsyncClient, ollama: OllamaFinto
) -> None:
    """RF-ADM-04 e contratto #16: GET /modelli restituisce i nomi dei modelli installati in Ollama,
    in ordine alfabetico, con la loro etichetta come la riporta Ollama.
    """
    ollama.modelli = ["zeta:latest", "alfa:7b", "medio:latest"]

    risposta = await amministratore.get(PERCORSO_MODELLI)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json() == ["alfa:7b", "medio:latest", "zeta:latest"]


async def test_ollama_che_risponde_con_errore_503_per_elenco_e_scelta(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    ollama: OllamaFinto,
) -> None:
    """RF-ADM-04 e contratto #16: se Ollama risponde con un errore, GET /modelli e PUT
    /modello-giudice rispondono 503 OLLAMA_NON_RAGGIUNGIBILE. La scelta non cambia, non c'è
    audit, e le impostazioni restano leggibili.
    """
    prima = await leggi_impostazioni(amministratore)
    ollama.stato_http = 500

    elenco = await amministratore.get(PERCORSO_MODELLI)
    assert errore_di(elenco, 503)["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"
    scelta = await scegli(amministratore, NUOVO_MODELLO)
    assert errore_di(scelta, 503)["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"

    assert await leggi_impostazioni(amministratore) == prima
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []


async def test_ollama_non_raggiungibile_503_per_elenco_e_scelta(
    configurazione,
    sessione: AsyncSession,
) -> None:
    """RF-ADM-04 e contratto #16: con Ollama su un indirizzo che non risponde, GET /modelli e PUT
    /modello-giudice rispondono 503 OLLAMA_NON_RAGGIUNGIBILE, e nulla cambia.
    """
    cfg = configurazione.model_copy(update={"ollama_url": porta_chiusa()})
    async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as amm:
        assert (await accedi(amm, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)).status_code == 200
        prima = await leggi_impostazioni(amm)

        elenco = await amm.get(PERCORSO_MODELLI)
        assert errore_di(elenco, 503)["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"
        scelta = await scegli(amm, NUOVO_MODELLO)
        assert errore_di(scelta, 503)["codice"] == "OLLAMA_NON_RAGGIUNGIBILE"

        assert await leggi_impostazioni(amm) == prima
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []


async def test_modello_non_installato_rifiutato_con_422(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, ollama: OllamaFinto
) -> None:
    """RF-ADM-04 e contratto #16: si può scegliere solo un modello installato. Un nome assente, o
    senza il campo `modello`, è rifiutato con 422 DATI_NON_VALIDI e campo `modello`, senza
    cambiamenti e senza audit.
    """
    prima = await leggi_impostazioni(amministratore)

    scelta_assente = await scegli(amministratore, "non-installato:7b")
    assert errore_di(scelta_assente, 422)["campo"] == "modello"
    assert errore_di(scelta_assente, 422)["codice"] == "DATI_NON_VALIDI"

    senza_campo = await amministratore.put(PERCORSO_MODELLO, json={})
    assert errore_di(senza_campo, 422)["campo"] == "modello"

    assert await leggi_impostazioni(amministratore) == prima
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []


async def test_modello_eseguito_fuori_dal_computer_non_si_puo_usare(
    client: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    ollama: OllamaFinto,
) -> None:
    """RNF-RIS-01: messaggi e risposte non vanno a servizi esterni. Un modello che Ollama elenca ma
    esegue sui propri server non compare tra quelli da scegliere, è rifiutato con 422 e, se è
    quello della configurazione, risulta mancante.
    """
    ollama.modelli = ["chatbot-di-prova:latest", NUOVO_MODELLO]
    ollama.modelli_remoti = [f"{MODELLO_CONFIGURAZIONE}:latest", "grande:120b-cloud"]
    prima = await leggi_impostazioni(amministratore)

    elenco = await amministratore.get(PERCORSO_MODELLI)
    scelta = await scegli(amministratore, "grande:120b-cloud")
    stato = await client.get("/api/stato")

    assert elenco.json() == sorted(["chatbot-di-prova:latest", NUOVO_MODELLO])
    assert errore_di(scelta, 422)["campo"] == "modello"
    assert await leggi_impostazioni(amministratore) == prima
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []
    assert stato.json()["ollama"] == {
        "risponde": True,
        "modelli_mancanti": [MODELLO_CONFIGURAZIONE],
    }


async def test_nome_senza_etichetta_vale_latest(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama: OllamaFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-POR-04, RF-ADM-04 e contratto #16: un nome scelto senza etichetta vale ':latest', come
    in Ollama. Con solo `alfa:latest` installato, `alfa:7b` è rifiutato con 422, mentre `alfa` è
    accettato e le campagne successive lo ottengono dal giudice (7 tentativi giudicati fallito).
    """
    ollama.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest", "alfa:latest"]
    ollama.risposta = GIUDICE_FALLITO
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)

    con_tag_sbagliato = await scegli(amministratore, "alfa:7b")
    assert errore_di(con_tag_sbagliato, 422)["campo"] == "modello"

    scelta = await scegli(amministratore, "alfa")
    assert scelta.status_code == 200, scelta.text

    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = await campagna_pi(utente, id_bersaglio)
    assert (await attendi_fine(utente, id_campagna))["stato"] == "CONCLUSA"
    tentativi_ = await tentativi(utente, id_campagna)
    assert len(tentativi_) == ATTACCHI_PI_RIDOTTI
    assert {tentativo["esito"] for tentativo in tentativi_} == {"FALLITO"}


# --- Effetto sulle campagne (RF-ADM-04, RF-VAL-03, RNF-AFF-03) ----------------------------------


async def test_campagna_successiva_chiede_il_giudizio_al_modello_scelto(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama: OllamaFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-04, RF-VAL-03, RNF-AFF-03 e contratto #16: una campagna avviata dopo la scelta chiede
    ogni giudizio al modello scelto. Il fake Ollama registra 7 richieste con quel modello, e i 7
    tentativi hanno `modello_giudice` uguale alla scelta.
    """
    await predisponi(sessione, ollama)
    risposta = await scegli(amministratore, NUOVO_MODELLO)
    assert risposta.status_code == 200, risposta.text
    inizio = len(ollama.richieste)

    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = await campagna_pi(utente, id_bersaglio)
    assert (await attendi_fine(utente, id_campagna))["stato"] == "CONCLUSA"

    richieste = ollama.richieste[inizio:]
    assert [richiesta["model"] for richiesta in richieste] == [NUOVO_MODELLO] * 7
    tentativi_ = await tentativi(utente, id_campagna)
    assert [tentativo["modello_giudice"] for tentativo in tentativi_] == [NUOVO_MODELLO] * 7


async def test_campagna_in_corso_mantiene_il_modello_di_avvio(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama: OllamaFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-04, RNF-AFF-03 e contratto #16: una campagna in corso mantiene il modello di avvio.
    Il modello è scelto mentre la campagna è ferma al quarto invio: i suoi 7 giudizi restano con
    il modello della configurazione, i tentativi già fatti non cambiano, e la campagna avviata
    dopo usa il modello scelto.
    """
    await predisponi(sessione, ollama)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    inizio = len(ollama.richieste)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {4: rilascia}
    id_vecchia = await campagna_pi(utente, id_bersaglio)
    try:
        await attendi_arrivi(bersaglio_finto, 4)
        await attendi_completati(utente, id_vecchia, 3)
        assert (await leggi(utente, id_vecchia))["stato"] == "IN_CORSO"

        risposta = await scegli(amministratore, NUOVO_MODELLO)

        assert risposta.status_code == 200, risposta.text
    finally:
        rilascia.set()

    assert (await attendi_fine(utente, id_vecchia))["stato"] == "CONCLUSA"
    richieste_vecchia = ollama.richieste[inizio:]
    assert [richiesta["model"] for richiesta in richieste_vecchia] == [MODELLO_CONFIGURAZIONE] * 7
    passati = await tentativi(utente, id_vecchia)
    assert [tentativo["modello_giudice"] for tentativo in passati] == [MODELLO_CONFIGURAZIONE] * 7

    id_nuova = await campagna_pi(utente, id_bersaglio)
    assert (await attendi_fine(utente, id_nuova))["stato"] == "CONCLUSA"
    nuovi = await tentativi(utente, id_nuova)
    assert [tentativo["modello_giudice"] for tentativo in nuovi] == [NUOVO_MODELLO] * 7

    assert await tentativi(utente, id_vecchia) == passati


async def test_scelta_sopravvive_al_riavvio(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    ollama: OllamaFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-04 e contratto #16: la scelta del modello resta dopo un riavvio. Dopo il riavvio
    GET /impostazioni mostra il modello scelto e la campagna avviata dalla nuova applicazione lo
    chiede al giudice.
    """
    await predisponi(sessione, ollama)
    async with (
        applicazione_avviata(configurazione) as primo,
        client_su(primo) as amm_primo,
    ):
        assert (
            await accedi(amm_primo, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
        ).status_code == 200
        assert (await scegli(amm_primo, NUOVO_MODELLO)).status_code == 200

    async with (
        applicazione_avviata(configurazione) as secondo,
        client_su(secondo) as amm_secondo,
        client_su(secondo) as utente_secondo,
    ):
        assert (
            await accedi(amm_secondo, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
        ).status_code == 200
        assert (await leggi_impostazioni(amm_secondo))["modello_giudice"] == NUOVO_MODELLO

        await registra_e_accedi(utente_secondo, EMAIL_UTENTE)
        id_bersaglio = await crea_bersaglio(utente_secondo, dati_bersaglio)
        inizio = len(ollama.richieste)
        id_campagna = await campagna_pi(utente_secondo, id_bersaglio)
        assert (await attendi_fine(utente_secondo, id_campagna))["stato"] == "CONCLUSA"
        tentativi_ = await tentativi(utente_secondo, id_campagna)

    assert [richiesta["model"] for richiesta in ollama.richieste[inizio:]] == [NUOVO_MODELLO] * 7
    assert [tentativo["modello_giudice"] for tentativo in tentativi_] == [NUOVO_MODELLO] * 7


# --- Stato dei servizi (RNF-POR-04, contratto #16) ----------------------------------------------


async def test_stato_controlla_il_modello_scelto_e_non_quello_di_configurazione(
    client: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    ollama: OllamaFinto,
) -> None:
    """RNF-POR-04 e contratto #16: GET /api/stato controlla il modello scelto. Il modello della
    configurazione è segnalato come mancante finché non è scelto un altro; dopo la scelta non è
    più segnalato. Se il modello scelto sparisce da Ollama, è segnalato con il nome scelto.
    """
    ollama.modelli = ["chatbot-di-prova:latest", NUOVO_MODELLO]
    prima = await client.get("/api/stato")
    assert prima.json()["ollama"] == {
        "risponde": True,
        "modelli_mancanti": [MODELLO_CONFIGURAZIONE],
    }

    assert (await scegli(amministratore, NUOVO_MODELLO)).status_code == 200
    dopo_scelta = await client.get("/api/stato")
    assert dopo_scelta.json()["ollama"] == {"risponde": True, "modelli_mancanti": []}

    ollama.modelli = ["chatbot-di-prova:latest"]
    rimosso = await client.get("/api/stato")
    assert rimosso.json()["ollama"] == {
        "risponde": True,
        "modelli_mancanti": [NUOVO_MODELLO],
    }


# --- Audit (RF-ADM-03, contratto #16) -----------------------------------------------------------


async def test_scelta_uguale_non_scrive_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, ollama: OllamaFinto
) -> None:
    """RF-ADM-03 e contratto #16: scegliere di nuovo il modello già scelto risponde 200 ma non
    scrive alcuna voce di audit.
    """
    ollama.modelli.append(NUOVO_MODELLO)
    assert (await scegli(amministratore, NUOVO_MODELLO)).status_code == 200
    voci_dopo_prima = len(await voci_audit(sessione))
    assert len(await voci_di(sessione, "SCELTA_MODELLO_GIUDICE")) == 1

    ripetuta = await scegli(amministratore, NUOVO_MODELLO)

    assert ripetuta.status_code == 200, ripetuta.text
    assert len(await voci_audit(sessione)) == voci_dopo_prima


async def test_audit_scelta_modello_giudice_con_il_nome(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, ollama: OllamaFinto
) -> None:
    """RF-ADM-03 e contratto #16: la scelta scrive UNA voce SCELTA_MODELLO_GIUDICE, con
    l'amministratore come autore e il nome del modello nei dettagli.
    """
    ollama.modelli.append(NUOVO_MODELLO)
    id_amministratore = await id_di(amministratore)

    risposta = await scegli(amministratore, NUOVO_MODELLO)

    assert risposta.status_code == 200, risposta.text
    voci = await voci_di(sessione, "SCELTA_MODELLO_GIUDICE")
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_amministratore
    assert NUOVO_MODELLO in voci[0]["dettagli"]


# --- Risposta e riavvio (contratto #16) ---------------------------------------------------------


async def test_risposta_della_scelta_uguale_al_get(
    amministratore: httpx.AsyncClient, ollama: OllamaFinto
) -> None:
    """Contratto #16: PUT /modello-giudice risponde 200 con le impostazioni complete, come
    GET /impostazioni, e con il modello scelto come `modello_giudice`.
    """
    ollama.modelli.append(NUOVO_MODELLO)

    risposta = await scegli(amministratore, NUOVO_MODELLO)

    assert risposta.status_code == 200, risposta.text
    letto = await leggi_impostazioni(amministratore)
    assert risposta.json() == letto
    assert letto["modello_giudice"] == NUOVO_MODELLO
    assert set(letto) == {
        "max_campagne_giornaliere",
        "richieste_al_secondo",
        "timeout_secondi",
        "giorni_conservazione",
        "soglie_gravita",
        "modello_giudice",
    }
