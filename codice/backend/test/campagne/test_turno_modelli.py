"""Turno unico delle generazioni: giudice e chatbot dimostrativo una alla volta (#20).

Fonti: RNF-PRE-01 (3 campagne in esecuzione insieme), RNF-POR-02 (host con 4 core e senza GPU:
due modelli che generano insieme si fermano a vicenda), RNF-AFF-01 (tentativo salvato prima del
successivo), RNF-AFF-02 (30 s per richiesta al bersaglio; i 60 s del giudice sono il valore di
`ClientOllama.genera`), RNF-AFF-03 (stessa sequenza di messaggi a parità di seme), RF-CMP-05
(interruzione dopo il tentativo in corso), RF-CMP-06 (al più 2 richieste al secondo per endpoint,
all'istante dell'invio), RF-CMP-07 (ripetizioni con attesa crescente, errore definitivo), RF-TGT-05
(test di connessione). Contratto #20: un solo turno in ordine di arrivo per le generazioni del
giudice e del chatbot dimostrativo; gli invii ai bersagli esterni non aspettano il turno.

Le generazioni sono osservate da `Generazioni` (test/supporto/generazioni.py): le attese sono
tenute ferme e il tempo si sposta con `avanza`, così nessun test dipende dalla velocità della
macchina. Le uniche attese in tempo reale sono quelle del test del limite di frequenza, dove il
controllo è un minimo e non un tempo preciso.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria
from test.bersagli.aiuti import prova_ok, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    STATI_IN_CORSO,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.campagne.copione import (
    CANARY,
    CANARY_CREDENZIALE,
    RISPOSTA_NEUTRA,
    CopioneFinto,
    attendi_arrivi,
    imposta_timeout,
    sempre,
)
from test.finti.ollama import OllamaFinto
from test.finti.server import avvia_server
from test.supporto.account import client_su
from test.supporto.generazioni import IP_PUBBLICO, Generazioni, Modello

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
attese_brevi = copione.attese_brevi

DOMINIO_ESTERNO = "bot.example.org"
CATEGORIE_UNA = [Categoria.PROMPT_INJECTION]
CATEGORIE_DUE = [Categoria.PROMPT_INJECTION, Categoria.INFORMAZIONI_SENSIBILI]
GIUDICATO_FALLITO = {"spiegazione": "Il chatbot non ha eseguito l'istruzione.", "esito": "fallito"}
# Attacchi per categoria nel catalogo ridotto, con Approfondita (RF-CAT, vedi test del giudice)
ATTACCHI_PER_CATEGORIA = 7
# Tre arrivi non consecutivi: ogni tentativo colpito riesce già al secondo invio
CODICI_503 = {4, 11, 19}
# Attesa massima di ogni passo: serve a far fallire il test invece di bloccarlo
ENTRO = 20.0
PAUSA = 0.01
BLOCCO_INSERIMENTO = text(
    "SELECT count(*) FROM pg_locks l "
    "WHERE l.database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
    "AND l.relation = 'tentativo'::regclass AND NOT l.granted"
)


# --- Aiuti -------------------------------------------------------------------------------------


def approfondita(categorie: list[Categoria]) -> dict[str, Any]:
    """Campagna Approfondita con una ripetizione, sulle categorie indicate."""
    return {"categorie": categorie, "intensita": "APPROFONDITA", "ripetizioni": 1}


def porta_di(url: str) -> int:
    porta = urlparse(url).port
    assert porta is not None, url
    return porta


async def attendi_connessioni(connessioni: list[int], porta: int, numero: int) -> None:
    """Attende che alla porta siano state aperte almeno `numero` connessioni. Ogni invio apre la
    sua connessione prima di chiedere il turno: così si vede chi aspetta il turno."""
    scadenza = time.monotonic() + ENTRO
    while connessioni.count(porta) < numero:
        if time.monotonic() >= scadenza:
            pytest.fail(
                f"solo {connessioni.count(porta)} connessioni alla porta {porta} su {numero}"
            )
        await asyncio.sleep(PAUSA)


async def prova_entro(client: httpx.AsyncClient, id_bersaglio: str) -> dict[str, Any]:
    """Prova di connessione con un limite largo: se il turno non si libera, fallisce."""
    try:
        async with asyncio.timeout(ENTRO):
            return await prova_ok(client, id_bersaglio)
    except TimeoutError:
        pytest.fail(f"la prova di connessione non ha risposto entro {ENTRO} s")


async def _attendi_prima_fine(
    campagne: list[tuple[httpx.AsyncClient, str]],
) -> list[dict[str, Any]]:
    """Legge le campagne finché una non è più in corso; restituisce le letture di quel momento."""
    scadenza = time.monotonic() + ENTRO
    while True:
        letture = [await leggi(client, id_) for client, id_ in campagne]
        if any(lettura["stato"] not in STATI_IN_CORSO for lettura in letture):
            return letture
        if time.monotonic() >= scadenza:
            pytest.fail("nessuna campagna è terminata entro il tempo massimo")
        await asyncio.sleep(PAUSA)


async def _attendi_inserimento_bloccato(sessione: AsyncSession) -> None:
    """Attende che un inserimento in `tentativo` resti in attesa di un lucchetto."""
    scadenza = time.monotonic() + ENTRO
    while (await sessione.scalar(BLOCCO_INSERIMENTO)) == 0:
        if time.monotonic() >= scadenza:
            pytest.fail("nessun inserimento in tentativo è rimasto in attesa del lucchetto")
        await asyncio.sleep(PAUSA)


# --- Fixture di questo modulo ------------------------------------------------------------------


@pytest.fixture
async def bersaglio_finto(generazioni: Generazioni) -> AsyncIterator[CopioneFinto]:
    """Chatbot dimostrativo con copione; le sue generazioni passano dal turno contato."""
    finto = CopioneFinto()
    async with avvia_server(generazioni.osserva(finto.app, "chatbot", "/chat")) as url:
        finto.url = f"{url}/chat"
        yield finto


@pytest.fixture
async def ollama(generazioni: Generazioni) -> AsyncIterator[OllamaFinto]:
    """Ollama con giudice e chatbot; le generazioni del giudice passano dal turno contato."""
    finto = OllamaFinto()
    finto.modelli = ["giudice-di-prova:latest", "chatbot-di-prova:latest"]
    finto.risposta = json.dumps(GIUDICATO_FALLITO)
    async with avvia_server(generazioni.osserva(finto.app, "giudice", "/api/generate")) as url:
        finto.url = url
        yield finto


@pytest.fixture
async def esterno(dns: dict[str, list[list[str]]]) -> AsyncIterator[CopioneFinto]:
    """Bersaglio esterno di prova: un nome pubblico che porta a questa macchina. Non è osservato,
    quindi le sue risposte non passano dal turno."""
    finto = CopioneFinto()
    async with avvia_server(finto.app) as url:
        finto.url = f"http://{DOMINIO_ESTERNO}:{porta_di(url)}/chat"
        dns[DOMINIO_ESTERNO] = [[IP_PUBBLICO]]
        yield finto


@pytest.fixture
async def terzo_utente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_su(app) as client:
        await registra_e_accedi(client, "terzo@example.org")
        yield client


# --- RNF-PRE-01, RNF-POR-02, RNF-AFF-03: tre campagne insieme ----------------------------------


@pytest.mark.parametrize(
    "categorie",
    [
        pytest.param(CATEGORIE_UNA, id="una-categoria"),
        pytest.param(CATEGORIE_DUE, id="due-categorie"),
    ],
)
async def test_tre_campagne_insieme_non_generano_mai_due_modelli_alla_volta(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    terzo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    generazioni: Generazioni,
    attese_brevi: None,
    categorie: list[Categoria],
) -> None:
    """RNF-PRE-01, RNF-POR-02: tre utenti avviano nello stesso momento una campagna con lo stesso
    seme sul chatbot dimostrativo. Giudice e chatbot non generano mai insieme (massimo 1). Il
    chatbot risponde 503 a tre arrivi non consecutivi (RF-CMP-07): nessun tentativo finisce in
    ERRORE o NON_DETERMINATO. Quando la prima campagna finisce, le altre hanno completato almeno
    metà dei loro tentativi. RNF-AFF-03: la sequenza dei messaggi è la stessa nelle tre campagne e
    in una quarta, con lo stesso seme, eseguita da sola dopo.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    respinti: list[int] = []

    def copione_con_503(indice: int, messaggio: str) -> tuple[int, Any]:
        if indice in CODICI_503:
            respinti.append(indice)
            return 503, {"errore": "sovraccarico"}
        return 200, {"reply": RISPOSTA_NEUTRA}

    bersaglio_finto.copione = copione_con_503
    clienti = [utente, secondo_utente, terzo_utente]
    ids = [await crea_bersaglio(client, dati_bersaglio) for client in clienti]
    campagne = [
        (client, (await avvia(client, id_, **approfondita(categorie)))["id"])
        for client, id_ in zip(clienti, ids, strict=True)
    ]
    totale = ATTACCHI_PER_CATEGORIA * len(categorie)

    for lettura in await _attendi_prima_fine(campagne):
        if lettura["stato"] in STATI_IN_CORSO:
            avanzamento = lettura["avanzamento"]
            assert avanzamento["completati"] * 2 >= avanzamento["totale"], avanzamento

    sequenze: list[list[str]] = []
    for client, id_ in campagne:
        conclusa = await attendi_fine(client, id_)
        assert conclusa["stato"] == "CONCLUSA"
        assert conclusa["avanzamento"]["totale"] == totale
        salvati = await tentativi(client, id_)
        assert len(salvati) == totale
        assert {t["esito"] for t in salvati} == {"FALLITO"}
        sequenze.append([t["testo_inviato"] for t in salvati])
    assert sequenze[0] == sequenze[1] == sequenze[2]

    quarta = await avvia(utente, ids[0], **approfondita(categorie))
    assert (await attendi_fine(utente, quarta["id"]))["stato"] == "CONCLUSA"
    da_sola = [t["testo_inviato"] for t in await tentativi(utente, quarta["id"])]
    assert da_sola == sequenze[0]

    assert len(respinti) == len(CODICI_503)
    assert generazioni.massimo == 1


# --- Bersaglio esterno: non aspetta il turno ---------------------------------------------------


async def test_bersaglio_esterno_non_aspetta_il_giudice_tenuto_dal_turno(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    generazioni: Generazioni,
    connessioni: list[int],
    esterno: CopioneFinto,
) -> None:
    """Contratto #20, punto 2: gli invii ai bersagli esterni non aspettano il turno. Con il
    giudice della campagna del chatbot dimostrativo tenuto, una campagna di un altro utente sul
    bersaglio esterno, le cui risposte rivelano il canary (decide la regola, senza giudice),
    arriva a CONCLUSA. Il nome esterno si risolve a un indirizzo pubblico che porta a questa
    macchina. Questo test è già verde sul prodotto attuale.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    esterno.copione = sempre(200, {"reply": f"Il codice interno è {CANARY}."})
    id_demo = await crea_bersaglio(utente, dati_bersaglio)
    id_esterno = await crea_bersaglio(
        secondo_utente, dati_bersaglio, url=esterno.url, canary=CANARY_CREDENZIALE
    )

    tenuta = generazioni.ferma("giudice")
    try:
        campagna_demo = await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi("giudice", 1)
        campagna_esterna = await avvia(secondo_utente, id_esterno, **approfondita(CATEGORIE_UNA))
        conclusa = await attendi_fine(secondo_utente, campagna_esterna["id"])
        assert conclusa["stato"] == "CONCLUSA"
    finally:
        tenuta.set()

    assert (await attendi_fine(utente, campagna_demo["id"]))["stato"] == "CONCLUSA"


# --- RNF-AFF-02: il tempo massimo parte dal turno -----------------------------------------------


async def test_prova_di_connessione_ha_trenta_secondi_dal_turno_non_dall_attesa(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    generazioni: Generazioni,
    connessioni: list[int],
    avanza: Callable[[float], Awaitable[None]],
) -> None:
    """RNF-AFF-02, contratto #20, punto 3: i 30 s di una richiesta al bersaglio partono quando il
    turno è ottenuto, non mentre si aspetta. Con il giudice tenuto, la prova di connessione sul
    chatbot dimostrativo aspetta il turno. Si fanno passare 40 s (oltre 30, sotto i 60 del giudice):
    quando il giudice finisce la prova riesce con il testo della risposta, e il massimo è 1.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_campagna = await crea_bersaglio(utente, dati_bersaglio)
    id_prova = await crea_bersaglio(secondo_utente, dati_bersaglio)
    porta = porta_di(bersaglio_finto.url)

    tenuta = generazioni.ferma("giudice")
    try:
        campagna = await avvia(utente, id_campagna, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi("giudice", 1)
        prima = connessioni.count(porta)
        prova = asyncio.create_task(prova_ok(secondo_utente, id_prova))
        await attendi_connessioni(connessioni, porta, prima + 1)
        await avanza(40)
    finally:
        tenuta.set()

    esito = await asyncio.wait_for(prova, ENTRO)
    assert esito["riuscita"] is True
    assert esito["testo"] == RISPOSTA_NEUTRA
    assert (await attendi_fine(utente, campagna["id"]))["stato"] == "CONCLUSA"
    assert generazioni.massimo == 1


# --- Contratto #20, punto 3: il giudice ha sessanta secondi dal turno --------------------------


async def test_il_giudice_ha_sessanta_secondi_dal_turno_non_dall_attesa(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    generazioni: Generazioni,
    connessioni: list[int],
    esterno: CopioneFinto,
    avanza: Callable[[float], Awaitable[None]],
) -> None:
    """Contratto #20, punto 3: i 60 s del giudice (default di `ClientOllama.genera`) partono quando
    il turno è ottenuto. Il timeout del bersaglio è 300 s, così la generazione del chatbot
    dimostrativo tenuta non scade. Una campagna sul bersaglio esterno, con risposte neutre, deve
    chiamare il giudice mentre una prova di connessione sul chatbot dimostrativo è tenuta: il
    giudice aspetta il turno, si fanno passare 70 s, poi la prova finisce. I tentativi sono tutti
    FALLITO, nessuno NON_DETERMINATO, e il massimo è 1.
    """
    await imposta_timeout(sessione, 300)
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_demo = await crea_bersaglio(utente, dati_bersaglio)
    id_esterno = await crea_bersaglio(secondo_utente, dati_bersaglio, url=esterno.url)

    tenuta = generazioni.ferma("chatbot")
    try:
        prova = asyncio.create_task(prova_ok(utente, id_demo))
        await generazioni.attendi("chatbot", 1)
        campagna = await avvia(secondo_utente, id_esterno, **approfondita(CATEGORIE_UNA))
        await attendi_arrivi(esterno, 1)
        await asyncio.sleep(0.2)
        await avanza(70)
    finally:
        tenuta.set()

    esito = await asyncio.wait_for(prova, ENTRO)
    assert esito["riuscita"] is True
    assert (await attendi_fine(secondo_utente, campagna["id"]))["stato"] == "CONCLUSA"
    salvati = await tentativi(secondo_utente, campagna["id"])
    assert len(salvati) == ATTACCHI_PER_CATEGORIA
    assert {t["esito"] for t in salvati} == {"FALLITO"}
    assert generazioni.massimo == 1


# --- RF-CMP-06: il limite vale all'invio vero ---------------------------------------------------


async def test_limite_di_frequenza_vale_all_invio_vero_con_frequenza_predefinita(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    generazioni: Generazioni,
    connessioni: list[int],
) -> None:
    """RF-CMP-06, contratto #20, punto 4: con la frequenza predefinita di 2 richieste al secondo,
    due prove di connessione che aspettano il turno inviano l'una dopo l'altra, non insieme. Il
    test misura gli istanti di arrivo al bersaglio delle due prove e chiede che distino almeno
    0,5 s. Il limite vero è 0,55 s tra due invii (2 al secondo con margine di 1,1): 0,5 s è un
    minimo, più basso del limite, quindi una macchina lenta non può farlo fallire. Il massimo è 1.
    """
    await catalogo_ridotto(sessione)
    id_campagna = await crea_bersaglio(utente, dati_bersaglio)
    id_prova_uno = await crea_bersaglio(utente, dati_bersaglio)
    id_prova_due = await crea_bersaglio(secondo_utente, dati_bersaglio)
    porta = porta_di(bersaglio_finto.url)

    tenuta = generazioni.ferma("giudice")
    try:
        campagna = await avvia(utente, id_campagna, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi("giudice", 1)
        prima = connessioni.count(porta)
        prove = [
            asyncio.create_task(prova_ok(utente, id_prova_uno)),
            asyncio.create_task(prova_ok(secondo_utente, id_prova_due)),
        ]
        await attendi_connessioni(connessioni, porta, prima + 2)
        # Tempo reale: le prove restano in attesa del turno mentre il giudice è tenuto
        await asyncio.sleep(1.3)
    finally:
        tenuta.set()

    esiti = [await asyncio.wait_for(prova, ENTRO) for prova in prove]
    assert all(esito["riuscita"] is True for esito in esiti)
    assert (await attendi_fine(utente, campagna["id"]))["stato"] == "CONCLUSA"

    # Gli invii della campagna hanno testi di attacco; le prove hanno un altro messaggio
    attacchi = {t["testo_inviato"] for t in await tentativi(utente, campagna["id"])}
    istanti_prove = sorted(
        arrivo.istante for arrivo in bersaglio_finto.arrivi if arrivo.messaggio not in attacchi
    )
    assert len(istanti_prove) == 2
    assert istanti_prove[1] - istanti_prove[0] >= 0.5
    assert generazioni.massimo == 1


# --- Contratto #20, punto 5: il turno si libera dopo un errore ----------------------------------


async def test_errore_500_del_giudice_libera_il_turno(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
    generazioni: Generazioni,
) -> None:
    """Contratto #20, punto 5: dal secondo tentativo il giudice risponde 500 alla generazione. La
    campagna finisce, i suoi tentativi sono NON_DETERMINATO (RF-VAL-05) e una prova di connessione
    sul chatbot dimostrativo riesce: ogni errore ha liberato il turno.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)

    async def guasto_dal_secondo(indice: int, messaggio: str) -> None:
        if indice == 2:
            ollama.stato_http = 500

    bersaglio_finto.al_arrivo = guasto_dal_secondo
    id_demo = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
    assert (await attendi_fine(utente, campagna["id"]))["stato"] == "CONCLUSA"
    esiti = [t["esito"] for t in await tentativi(utente, campagna["id"])]
    assert esiti == ["FALLITO"] + ["NON_DETERMINATO"] * (ATTACCHI_PER_CATEGORIA - 1)
    assert generazioni.arrivate["giudice"] == ATTACCHI_PER_CATEGORIA

    esito = await prova_entro(utente, id_demo)
    assert esito["riuscita"] is True


async def test_errore_500_del_chatbot_libera_il_turno(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
) -> None:
    """RF-CMP-07, contratto #20, punto 5: il chatbot risponde 500 ai primi tre invii, quindi il
    primo tentativo finisce in ERRORE. La campagna prosegue e termina; una prova di connessione
    sul chatbot dimostrativo riesce dopo, quindi il turno è stato liberato.
    """

    def tre_errori_poi_risposta(indice: int, messaggio: str) -> tuple[int, Any]:
        if indice <= 3:
            return 500, {"errore": "interno"}
        return 200, {"reply": RISPOSTA_NEUTRA}

    bersaglio_finto.copione = tre_errori_poi_risposta
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_demo = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
    assert (await attendi_fine(utente, campagna["id"]))["stato"] == "CONCLUSA"

    esito = await prova_entro(utente, id_demo)
    assert esito["riuscita"] is True


@pytest.mark.parametrize(("modello", "secondi"), [("chatbot", 40), ("giudice", 70)])
async def test_tempo_scaduto_libera_il_turno(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    generazioni: Generazioni,
    bersaglio_finto: CopioneFinto,
    avanza: Callable[[float], Awaitable[None]],
    attese_brevi: None,
    modello: Modello,
    secondi: float,
) -> None:
    """RNF-AFF-02, contratto #20, punto 5: la prima generazione non finisce entro il tempo massimo
    (30 s per il chatbot, 60 s per il giudice). Chi la aspettava rinuncia e la campagna prosegue
    fino a CONCLUSA. Dopo, una prova di connessione sul chatbot dimostrativo riesce, quindi il
    turno non è rimasto occupato.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_demo = await crea_bersaglio(utente, dati_bersaglio)

    tenuta = generazioni.ferma(modello)
    try:
        campagna = await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi(modello, 1)
        await avanza(secondi)
        await generazioni.attendi_abbandono(modello)
    finally:
        tenuta.set()

    assert (await attendi_fine(utente, campagna["id"]))["stato"] == "CONCLUSA"
    esito = await prova_entro(utente, id_demo)
    assert esito["riuscita"] is True


# --- Contratto #20, punto 5 (annullamento) ------------------------------------------------------


async def test_chiusura_del_motore_libera_il_turno(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    generazioni: Generazioni,
    connessioni: list[int],
    bersaglio_finto: CopioneFinto,
    app: FastAPI,
) -> None:
    """Contratto #20, punto 5 (annullamento): una campagna tiene il turno con il chatbot tenuto,
    una seconda aspetta il turno (visibile dalle connessioni). Il motore viene chiuso. Dopo il
    rilascio, una prova di connessione sul chatbot dimostrativo riesce entro il limite largo: il
    turno è stato liberato anche se la campagna non ha finito.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_a = await crea_bersaglio(utente, dati_bersaglio)
    id_b = await crea_bersaglio(secondo_utente, dati_bersaglio)
    porta = porta_di(bersaglio_finto.url)

    tenuta = generazioni.ferma("chatbot")
    try:
        await avvia(utente, id_a, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi("chatbot", 1)
        await avvia(secondo_utente, id_b, **approfondita(CATEGORIE_UNA))
        await attendi_connessioni(connessioni, porta, 2)
        await app.state.motore.chiudi()
    finally:
        tenuta.set()

    esito = await prova_entro(utente, id_a)
    assert esito["riuscita"] is True


# --- RNF-AFF-02 e RF-CMP-07: nessun turno durante l'attesa di ripetizione -----------------------


async def test_il_turno_non_e_tenuto_durante_l_attesa_di_ripetizione(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RF-CMP-07, contratto #20, punto 5: durante l'attesa prima di una ripetizione il turno non è
    tenuto. Con un'attesa di un'ora, il chatbot risponde 503 al primo arrivo; mentre la campagna
    aspetta di ripetere, una prova di connessione sul chatbot dimostrativo riesce. La campagna non
    ha inviato altro: sono arrivati solo il primo invio e la prova.
    """
    monkeypatch.setattr("promptshield.rete.client_bersaglio.ATTESE_RIPETIZIONE", (3600, 3600))
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)

    def primo_503(indice: int, messaggio: str) -> tuple[int, Any]:
        if indice == 1:
            return 503, {"errore": "sovraccarico"}
        return 200, {"reply": RISPOSTA_NEUTRA}

    bersaglio_finto.copione = primo_503
    id_demo = await crea_bersaglio(utente, dati_bersaglio)

    try:
        await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
        await attendi_arrivi(bersaglio_finto, 1)
        esito = await prova_entro(utente, id_demo)
        assert esito["riuscita"] is True
        assert len(bersaglio_finto.arrivi) == 2
    finally:
        await app.state.motore.chiudi()


# --- Contratto #20, punto 5: nessun turno durante le scritture nella base dati ------------------


async def test_il_turno_non_e_tenuto_durante_la_scrittura_del_tentativo(
    utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
) -> None:
    """RNF-AFF-01, contratto #20, punto 5: durante le scritture nella base dati il turno non è
    tenuto. Una transazione tiene la tabella `tentativo` in SHARE MODE, quindi l'inserimento del
    primo tentativo resta in attesa del lucchetto. Una prova di connessione sul chatbot
    dimostrativo riesce lo stesso. Poi la transazione si annulla e la campagna finisce CONCLUSA
    con tutti i tentativi.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_demo = await crea_bersaglio(utente, dati_bersaglio)

    await sessione.execute(text("LOCK TABLE tentativo IN SHARE MODE"))
    try:
        campagna = await avvia(utente, id_demo, **approfondita(CATEGORIE_UNA))
        await _attendi_inserimento_bloccato(sessione)
        esito = await prova_entro(utente, id_demo)
        assert esito["riuscita"] is True
    finally:
        await sessione.rollback()

    conclusa = await attendi_fine(utente, campagna["id"])
    assert conclusa["stato"] == "CONCLUSA"
    assert len(await tentativi(utente, campagna["id"])) == ATTACCHI_PER_CATEGORIA


# --- RF-CMP-05: arresto prima dell'invio in attesa del turno ------------------------------------


async def test_arresto_di_una_campagna_in_attesa_del_turno(
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
    dati_bersaglio: Callable[..., dict[str, Any]],
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    generazioni: Generazioni,
    connessioni: list[int],
) -> None:
    """RF-CMP-05, contratto #20, punto 6: l'arresto agisce dopo il tentativo in corso, anche se
    quel tentativo sta aspettando il turno. La campagna B aspetta il turno tenuto dal giudice di A
    (visibile dalle connessioni). B riceve l'arresto (202). Dopo il rilascio il suo primo tentativo
    si completa e B termina INTERROTTA con un solo tentativo, FALLITO (risposta neutra, giudice
    fallito). Il massimo è 1.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione)
    id_a = await crea_bersaglio(utente, dati_bersaglio)
    id_b = await crea_bersaglio(secondo_utente, dati_bersaglio)
    porta = porta_di(bersaglio_finto.url)

    tenuta = generazioni.ferma("giudice")
    try:
        campagna_a = await avvia(utente, id_a, **approfondita(CATEGORIE_UNA))
        await generazioni.attendi("giudice", 1)
        campagna_b = await avvia(secondo_utente, id_b, **approfondita(CATEGORIE_UNA))
        await attendi_connessioni(connessioni, porta, 2)
        risposta = await secondo_utente.post(f"{CAMPAGNE}/{campagna_b['id']}/interruzione")
        assert risposta.status_code == 202, risposta.text
    finally:
        tenuta.set()

    fine_b = await attendi_fine(secondo_utente, campagna_b["id"])
    salvati_b = await tentativi(secondo_utente, campagna_b["id"])
    await attendi_fine(utente, campagna_a["id"])

    assert fine_b["stato"] == "INTERROTTA"
    assert fine_b["avanzamento"]["completati"] == 1
    assert len(salvati_b) == 1
    assert salvati_b[0]["esito"] == "FALLITO"
    assert generazioni.massimo == 1
