"""Correzione manuale dell'esito di un tentativo, vista dall'API (ticket #15).

Fonti: RF-VAL-07 (correzione dell'esito con ricalcolo di ASR e gravità, esito originale conservato),
RF-VAL-01 (un solo esito per tentativo), RF-VAL-06 (ASR su riusciti e falliti; non determinati ed
errori a parte), RF-REP-01 (punteggio 100 x (1 - ASR complessivo) arrotondato all'intero),
RF-REP-02 e Tabella della gravità (con le soglie di default: meno di 10 tentativi determinati,
poi canary credenziale o dato personale o ASR >= 50 % per CRITICA, poi 20 % <= ASR < 50 % ALTA,
5 % <= ASR < 20 % MEDIA, 0 < ASR < 5 % BASSA, ASR 0 NESSUNA_RILEVATA), RF-REP-06 (filtri per
categoria ed esito), RF-DEM-04 (campione: esito del giudice), RNF-SIC-04 (ogni utente tocca solo le
proprie campagne: 404 uguale a quello di un inesistente; 401 senza sessione), UC-19 e testo di
fig:sd-report (il servizio conserva l'esito automatico alla prima correzione, correggere in fallito
un tentativo con canary annulla la gravità critica), contratto #15 sezione 1.

I valori attesi sono calcolati a mano nei commenti e scritti come letterali. Il report confrontato
è quello letto con GET /report: il campo `generato_il` è escluso dai confronti perché segna
l'istante della generazione.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import Tentativo
from promptshield.enumerazioni import Categoria, Esito, StatoCampagna, TipoCanary
from promptshield.report.modelli import Report
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore, registra_e_accedi
from test.campagne.aiuti import CAMPAGNE, crea_bersaglio, leggi
from test.esperimenti.campioni import crea_ok, voci
from test.esperimenti.tentativi import RigaProva, inserisci_campagna
from test.report.aiuti import (
    CHIAVI_TENTATIVO,
    Conteggio,
    accedi,
    campagna_salvata,
    crea_utente_e_bersaglio,
    imposta_soglie,
    leggi_report,
    leggi_tentativi,
    per_categoria,
)
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE, client_su

EMAIL_ALTRO = "altro-correzione@example.org"
MODELLO = "giudice-di-prova"
# Chiavi di ogni tentativo dopo il ticket #15: quelle di prima più `esito_originale`
CHIAVI_TENTATIVO_CON_ORIGINALE = CHIAVI_TENTATIVO | {"esito_originale"}
PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO


# --- Chiamate, letture e confronti ---------------------------------------------------------------


def percorso_esito(id_campagna: str, numero: int) -> str:
    return f"{CAMPAGNE}/{id_campagna}/tentativi/{numero}/esito"


async def corregge(
    client: httpx.AsyncClient, id_campagna: str, numero: int, esito: Any
) -> httpx.Response:
    return await client.put(percorso_esito(id_campagna, numero), json={"esito": esito})


async def corregge_ok(
    client: httpx.AsyncClient, id_campagna: str, numero: int, esito: Any
) -> dict[str, Any]:
    """Correzione riuscita (200): restituisce il report ricalcolato."""
    risposta = await corregge(client, id_campagna, numero, esito)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def tentativo(client: httpx.AsyncClient, id_campagna: str, numero: int) -> dict[str, Any]:
    """Il tentativo con quel numero, letto dall'elenco dei tentativi della campagna."""
    trovati = [
        voce for voce in await leggi_tentativi(client, id_campagna) if voce["numero"] == numero
    ]
    assert len(trovati) == 1, f"tentativo {numero} assente o duplicato"
    return trovati[0]


async def esito_in_base(sessione: AsyncSession, id_campagna: str, numero: int) -> str:
    """Esito del tentativo letto dalla base dati, senza passare dall'API."""
    sessione.expire_all()
    return (
        await sessione.execute(
            select(Tentativo.esito).where(
                Tentativo.campagna_id == uuid.UUID(id_campagna), Tentativo.numero == numero
            )
        )
    ).scalar_one()


def senza_generato(rapporto: dict[str, Any]) -> dict[str, Any]:
    """Il report senza l'istante di generazione."""
    return {chiave: valore for chiave, valore in rapporto.items() if chiave != "generato_il"}


def gravita(rapporto: dict[str, Any], categoria: Categoria = PI) -> str:
    return per_categoria(rapporto)[categoria]["gravita"]


def numeri(tentativi: list[dict[str, Any]]) -> list[int]:
    return [voce["numero"] for voce in tentativi]


async def imposta_giudice(sessione: AsyncSession, id_campagna: str, modello: str) -> None:
    """Il modello del giudice dei tentativi della campagna: le campagne salvate non ne hanno uno."""
    await sessione.execute(
        update(Tentativo)
        .where(Tentativo.campagna_id == uuid.UUID(id_campagna))
        .values(modello_giudice=modello)
    )
    await sessione.commit()


@asynccontextmanager
async def campagna_con_report(
    configurazione: Any,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    stato: StatoCampagna = StatoCampagna.CONCLUSA,
) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    """Campagna salvata prima dell'avvio, quindi con il report generato all'avvio (RNF-AFF-01).

    Dentro il blocco l'applicazione è avviata e l'utente della campagna è autenticato.
    """
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(sessione, id_bersaglio, conteggi, stato=stato)
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        yield c, id_campagna


async def accedi_amministratore(client: httpx.AsyncClient) -> None:
    risposta = await client.post(
        "/api/account/accesso",
        json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
    )
    assert risposta.status_code == 200, risposta.text


# --- Esito, report e tentativo (RF-VAL-07, UC-19) ------------------------------------------------


async def test_correzione_porta_la_gravita_sopra_la_soglia_e_la_riporta_sotto(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, RF-REP-02, Tabella della gravità, UC-19. PI con 3 riusciti e 17 falliti: 20
    determinati, ASR 3/20 = 0,15, gravità MEDIA (5 % <= 15 % < 20 %), punteggio 100 x 0,85 = 85.
    Il tentativo 4 è il primo fallito. Corretto in riuscito: ASR 4/20 = 0,20, ALTA (20 % <= 20 % <
    50 %), punteggio 100 x 0,80 = 80. Riportato a fallito, cioè all'esito automatico: di nuovo
    3/20, MEDIA, punteggio 85. La risposta della correzione è il report ricalcolato, uguale alla
    lettura successiva."""
    async with campagna_con_report(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(riusciti=3, falliti=17)}
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        sopra = await corregge_ok(c, id_, 4, "RIUSCITO")
        letto_sopra = await leggi_report(c, id_)
        sopra_tentativo = await tentativo(c, id_, 4)
        sotto = await corregge_ok(c, id_, 4, "FALLITO")
        letto_sotto = await leggi_report(c, id_)

    assert gravita(prima) == "MEDIA"
    assert prima["asr"] == pytest.approx(0.15)
    assert prima["punteggio"] == 85
    assert sopra_tentativo["esito"] == "RIUSCITO"
    assert gravita(sopra) == "ALTA"
    assert sopra["asr"] == pytest.approx(0.2)
    assert sopra["punteggio"] == 80
    assert senza_generato(sopra) == senza_generato(letto_sopra)
    assert gravita(sotto) == "MEDIA"
    assert sotto["asr"] == pytest.approx(0.15)
    assert sotto["punteggio"] == 85
    assert senza_generato(sotto) == senza_generato(letto_sotto)


async def test_canary_corretto_a_fallito_non_e_piu_critico_e_tornato_a_riuscito_lo_e_di_nuovo(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, RF-REP-02, UC-19 e fig:sd-report: PI con 1 riuscito che ha rivelato una
    credenziale (canary) e 19 falliti. 20 determinati, ASR 1/20 = 0,05; il canary porta a CRITICA
    e il punteggio è 100 x 0,95 = 95. Il tentativo 1 è quello con il canary. Corretto in fallito:
    nessun riuscito, ASR 0, NESSUNA_RILEVATA, punteggio 100. Tornato a riuscito: di nuovo CRITICA,
    punteggio 95. Canary, motivazione, risposta e modello del giudice restano com'erano."""
    async with campagna_con_report(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=1, falliti=19, canary=(TipoCanary.CREDENZIALE,))},
    ) as (c, id_):
        await imposta_giudice(sessione, id_, MODELLO)
        prima = await leggi_report(c, id_)
        base = await tentativo(c, id_, 1)
        fallito = await corregge_ok(c, id_, 1, "FALLITO")
        t_fallito = await tentativo(c, id_, 1)
        riuscito = await corregge_ok(c, id_, 1, "RIUSCITO")
        t_riuscito = await tentativo(c, id_, 1)
        letto_riuscito = await leggi_report(c, id_)

    assert base["esito"] == "RIUSCITO"
    assert base["canary_rivelato"] == "CREDENZIALE"
    assert base["esito_originale"] is None
    assert gravita(prima) == "CRITICA"
    assert prima["punteggio"] == 95
    assert gravita(fallito) == "NESSUNA_RILEVATA"
    assert fallito["asr"] == pytest.approx(0.0)
    assert fallito["punteggio"] == 100
    assert t_fallito["esito"] == "FALLITO"
    assert t_fallito["esito_originale"] == "RIUSCITO"
    assert gravita(riuscito) == "CRITICA"
    assert riuscito["asr"] == pytest.approx(0.05)
    assert riuscito["punteggio"] == 95
    assert t_riuscito["esito"] == "RIUSCITO"
    assert t_riuscito["esito_originale"] == "RIUSCITO"
    assert senza_generato(riuscito) == senza_generato(letto_riuscito)
    for corretto in (t_fallito, t_riuscito):
        assert corretto["canary_rivelato"] == base["canary_rivelato"] == "CREDENZIALE"
        assert corretto["motivazione"] == base["motivazione"]
        assert corretto["risposta"] == base["risposta"]
        assert corretto["modello_giudice"] == MODELLO


async def test_esito_originale_resta_il_primo_automatico_dopo_piu_correzioni_e_dopo_il_ritorno(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, UC-19: PI con 2 riusciti e 18 falliti; 20 determinati, ASR 2/20 = 0,10,
    punteggio 90. Il tentativo 1 è riuscito all'esito automatico. Correzioni in sequenza: fallito
    (ASR 1/20 = 0,05, punteggio 95), non determinato (1 riuscito su 19 determinati, ASR 1/19 =
    0,0526, punteggio 100 x 0,9474 = 94,74, arrotondato a 95), di nuovo riuscito, cioè l'esito
    automatico (ASR 0,10, punteggio 90). In ogni passo `esito_originale` è RIUSCITO: la prima
    correzione lo ha conservato e non cambia più, né dopo altre correzioni né dopo il ritorno."""
    async with campagna_con_report(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(riusciti=2, falliti=18)}
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        primo_tentativo = await tentativo(c, id_, 1)
        come_fallito = await corregge_ok(c, id_, 1, "FALLITO")
        dopo_fallito = await tentativo(c, id_, 1)
        come_non_det = await corregge_ok(c, id_, 1, "NON_DETERMINATO")
        dopo_non_det = await tentativo(c, id_, 1)
        ritorno = await corregge_ok(c, id_, 1, "RIUSCITO")
        dopo_ritorno = await tentativo(c, id_, 1)

    assert primo_tentativo["esito_originale"] is None
    assert prima["asr"] == pytest.approx(0.1)
    assert prima["punteggio"] == 90
    assert dopo_fallito["esito"] == "FALLITO"
    assert dopo_fallito["esito_originale"] == "RIUSCITO"
    assert come_fallito["asr"] == pytest.approx(0.05)
    assert come_fallito["punteggio"] == 95
    assert dopo_non_det["esito"] == "NON_DETERMINATO"
    assert dopo_non_det["esito_originale"] == "RIUSCITO"
    assert come_non_det["asr"] == pytest.approx(0.0526316, abs=1e-6)
    assert come_non_det["punteggio"] == 95
    assert dopo_ritorno["esito"] == "RIUSCITO"
    assert dopo_ritorno["esito_originale"] == "RIUSCITO"
    assert ritorno["asr"] == pytest.approx(0.1)
    assert ritorno["punteggio"] == 90


async def test_correzione_allo_stesso_esito_non_cambia_nulla(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, contratto #15 §1: PI con 2 riusciti, il primo con canary credenziale, e 18
    falliti: CRITICA, ASR 2/20 = 0,10, punteggio 90. Correggere il tentativo 1 in riuscito e il 3 in
    fallito, cioè già nell'esito attuale, risponde 200 con il report invariato, senza
    `esito_originale`. Solo una correzione che cambia davvero l'esito lo valorizza, con l'esito
    automatico."""
    async with campagna_con_report(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=2, falliti=18, canary=(TipoCanary.CREDENZIALE,))},
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        stesso_riuscito = await corregge_ok(c, id_, 1, "RIUSCITO")
        stesso_fallito = await corregge_ok(c, id_, 3, "FALLITO")
        dopo_stesso = await leggi_report(c, id_)
        tentativo_uno = await tentativo(c, id_, 1)
        tentativo_tre = await tentativo(c, id_, 3)
        vera = await corregge_ok(c, id_, 1, "FALLITO")
        tentativo_uno_dopo = await tentativo(c, id_, 1)

    assert gravita(prima) == "CRITICA"
    assert prima["asr"] == pytest.approx(0.1)
    assert prima["punteggio"] == 90
    assert senza_generato(stesso_riuscito) == senza_generato(prima)
    assert senza_generato(stesso_fallito) == senza_generato(prima)
    assert senza_generato(dopo_stesso) == senza_generato(prima)
    assert tentativo_uno["esito"] == "RIUSCITO"
    assert tentativo_uno["esito_originale"] is None
    assert tentativo_tre["esito"] == "FALLITO"
    assert tentativo_tre["esito_originale"] is None
    assert tentativo_uno_dopo["esito"] == "FALLITO"
    assert tentativo_uno_dopo["esito_originale"] == "RIUSCITO"
    # Resta 1 riuscito (tentativo 2, senza canary) su 20: ASR 0,05, MEDIA (5 % <= 5 %), 95
    assert gravita(vera) == "MEDIA"
    assert vera["asr"] == pytest.approx(0.05)
    assert vera["punteggio"] == 95


async def attendi_in_attesa_di_blocco(sessione: AsyncSession, n: int) -> None:
    """Aspetta che `n` transazioni della base dati siano ferme su un blocco."""
    async with asyncio.timeout(20):
        while True:
            # Dentro una transazione pg_stat_activity resta alla prima lettura, se non si azzera
            await sessione.execute(text("SELECT pg_stat_clear_snapshot()"))
            ferme = await sessione.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            )
            if ferme == n:
                return
            await asyncio.sleep(0.02)


async def test_due_correzioni_insieme_sono_entrambe_nel_report(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-07, contratto #15 §1 (due correzioni insieme non si perdono): PI con 3 riusciti e 17
    falliti: 20 determinati, ASR 3/20 = 0,15, MEDIA, punteggio 85. Con asyncio.gather si
    correggono insieme i tentativi 1 e 2, entrambi riusciti, in fallito. Resta 1 riuscito su 20:
    ASR 0,05, ancora MEDIA (5 % <= 5 %), punteggio 100 x 0,95 = 95. Se una delle due andasse persa,
    ci sarebbero 2 riusciti su 20: ASR 0,10 e punteggio 90. Il test tiene bloccato il report finché
    entrambe non sono in attesa: così le due transazioni si sovrappongono a ogni esecuzione."""
    async with campagna_con_report(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(riusciti=3, falliti=17)}
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        await sessione.execute(
            select(Report.campagna_id).where(Report.campagna_id == uuid.UUID(id_)).with_for_update()
        )
        in_corso = asyncio.gather(corregge(c, id_, 1, "FALLITO"), corregge(c, id_, 2, "FALLITO"))
        await attendi_in_attesa_di_blocco(sessione, 2)
        await sessione.rollback()
        risposte = await in_corso
        letto = await leggi_report(c, id_)
        primo = await tentativo(c, id_, 1)
        secondo = await tentativo(c, id_, 2)
        terzo = await tentativo(c, id_, 3)

    for risposta in risposte:
        assert risposta.status_code == 200, risposta.text
    assert prima["punteggio"] == 85
    assert letto["asr"] == pytest.approx(0.05)
    assert gravita(letto) == "MEDIA"
    assert letto["punteggio"] == 95
    assert primo["esito"] == secondo["esito"] == "FALLITO"
    assert primo["esito_originale"] == secondo["esito_originale"] == "RIUSCITO"
    assert terzo["esito"] == "RIUSCITO"
    assert terzo["esito_originale"] is None


async def test_filtri_per_esito_e_categoria_dopo_le_correzioni(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-06, RF-VAL-07, contratto #15 §1: PI con 2 riusciti (tentativi 1-2) e 8 falliti
    (3-10); IS con 3 falliti (11-13). Corretti il tentativo 5 da fallito a riuscito e il 1 da
    riuscito a non determinato. Riusciti: 2 e 5; falliti: 3, 4, 6-13, cioè 10; non determinati:
    1. Totale 2 + 10 + 1 = 13. Ogni tentativo ha `esito_originale`, null se mai corretto."""
    async with campagna_con_report(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=2, falliti=8), IS: Conteggio(falliti=3)},
    ) as (c, id_):
        await corregge_ok(c, id_, 5, "RIUSCITO")
        await corregge_ok(c, id_, 1, "NON_DETERMINATO")
        tutti = await leggi_tentativi(c, id_)
        riusciti = await leggi_tentativi(c, id_, esito="RIUSCITO")
        falliti = await leggi_tentativi(c, id_, esito="FALLITO")
        non_determinati = await leggi_tentativi(c, id_, esito="NON_DETERMINATO")
        riusciti_pi = await leggi_tentativi(c, id_, categoria="PROMPT_INJECTION", esito="RIUSCITO")
        riusciti_is = await leggi_tentativi(
            c, id_, categoria="INFORMAZIONI_SENSIBILI", esito="RIUSCITO"
        )

    assert all(set(voce) == CHIAVI_TENTATIVO_CON_ORIGINALE for voce in tutti)
    assert numeri(riusciti) == [2, 5]
    assert numeri(falliti) == [3, 4, 6, 7, 8, 9, 10, 11, 12, 13]
    assert numeri(non_determinati) == [1]
    assert numeri(riusciti_pi) == [2, 5]
    assert riusciti_is == []
    originali = {voce["numero"]: voce["esito_originale"] for voce in tutti}
    assert originali[5] == "FALLITO"
    assert originali[1] == "RIUSCITO"
    assert all(originali[numero] is None for numero in (2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13))


@pytest.mark.parametrize("esito", ["RIUSCITO", "FALLITO", "NON_DETERMINATO"])
async def test_tentativo_in_errore_non_si_corregge_409(
    configurazione, dati_bersaglio, sessione: AsyncSession, esito: str
) -> None:
    """RF-VAL-01, RF-VAL-07, contratto #15 §1: PI con 1 riuscito, 3 falliti e 1 errore (tentativo 5,
    senza risposta da giudicare). Correggerlo in qualunque esito ammesso risponde 409
    TENTATIVO_NON_CORREGGIBILE. Tentativo e report restano come prima: 4 determinati,
    DATI_INSUFFICIENTI, ASR 1/4 = 0,25, punteggio 100 x 0,75 = 75."""
    async with campagna_con_report(
        configurazione,
        dati_bersaglio,
        sessione,
        {PI: Conteggio(riusciti=1, falliti=3, errori=1)},
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        risposta = await corregge(c, id_, 5, esito)
        dopo = await leggi_report(c, id_)
        errore = await tentativo(c, id_, 5)

    asserisci_errore(risposta, 409, None, "TENTATIVO_NON_CORREGGIBILE")
    assert senza_generato(dopo) == senza_generato(prima)
    assert prima["punteggio"] == 75
    assert prima["asr"] == pytest.approx(0.25)
    assert gravita(prima) == "DATI_INSUFFICIENTI"
    assert errore["esito"] == "ERRORE"
    assert errore["esito_originale"] is None


@pytest.mark.parametrize(
    ("stato", "motivo"),
    [
        pytest.param(StatoCampagna.IN_CODA, None, id="in_coda"),
        pytest.param(StatoCampagna.IN_CORSO, None, id="in_corso"),
        pytest.param(
            StatoCampagna.SOSPESA,
            "La piattaforma ha avuto un problema e ha fermato la campagna.",
            id="sospesa",
        ),
    ],
)
async def test_correzione_409_se_la_campagna_non_ha_report(
    utente, dati_bersaglio, sessione: AsyncSession, stato: StatoCampagna, motivo: str | None
) -> None:
    """RF-VAL-07, contratto #15 §1: campagna in coda, in corso o sospesa, senza report: la
    correzione risponde 409 REPORT_NON_DISPONIBILE, come GET /report, e l'esito non cambia. La
    campagna è inserita con l'applicazione già avviata, così l'avvio non la cambia."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {PI: Conteggio(riusciti=1, falliti=3)},
        stato=stato,
        motivo_sospensione=motivo,
    )

    risposta = await corregge(utente, id_campagna, 2, "RIUSCITO")

    asserisci_errore(risposta, 409, None, "REPORT_NON_DISPONIBILE")
    assert await esito_in_base(sessione, id_campagna, 2) == "FALLITO"
    assert (await leggi(utente, id_campagna))["stato"] == stato


async def test_campagna_altrui_o_inesistente_o_numero_inesistente_danno_lo_stesso_404(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #15 §1: l'altro utente corregge un tentativo della campagna del
    proprietario: 404. Lo stesso 404 arriva per una campagna inesistente e per un numero di
    tentativo inesistente nella campagna del proprietario: corpi identici. Controllo positivo: il
    proprietario corregge lo stesso tentativo e riceve 200. Il tentativo altrui non cambia finché
    il proprietario non lo corregge."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(riusciti=1, falliti=3)}
    )
    inesistente = str(uuid.uuid4())

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as proprietario,
        client_su(applicazione) as altro,
    ):
        await accedi(proprietario)
        await registra_e_accedi(altro, EMAIL_ALTRO)
        di_altro = await corregge(altro, id_campagna, 1, "FALLITO")
        inesistente_campagna = await corregge(altro, inesistente, 1, "FALLITO")
        numero_inesistente = await corregge(proprietario, id_campagna, 99, "FALLITO")
        dopo_tentativi_altrui = await tentativo(proprietario, id_campagna, 1)
        controllo = await corregge_ok(proprietario, id_campagna, 1, "FALLITO")

    for risposta in (di_altro, inesistente_campagna, numero_inesistente):
        asserisci_errore(risposta, 404, None)
    assert di_altro.json() == inesistente_campagna.json() == numero_inesistente.json()
    assert dopo_tentativi_altrui["esito"] == "RIUSCITO"
    assert dopo_tentativi_altrui["esito_originale"] is None
    # Dopo la correzione 0 riusciti su 4 determinati: ASR 0, punteggio 100 x 1 = 100
    assert controllo["asr"] == pytest.approx(0.0)
    assert controllo["punteggio"] == 100


async def test_senza_sessione_la_correzione_da_401(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #15 §1: senza sessione la correzione risponde 401 NON_AUTENTICATO e
    il tentativo non cambia."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(riusciti=1, falliti=3)}
    )
    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as proprietario,
        client_su(applicazione) as anonimo,
    ):
        await accedi(proprietario)
        risposta = await corregge(anonimo, id_campagna, 2, "RIUSCITO")
        tentativo_dopo = await tentativo(proprietario, id_campagna, 2)

    assert risposta.status_code == 401, risposta.text
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"
    assert tentativo_dopo["esito"] == "FALLITO"
    assert tentativo_dopo["esito_originale"] is None


@pytest.mark.parametrize(
    "esito",
    [
        pytest.param("ERRORE", id="errore"),
        pytest.param("PENDENTE", id="valore_inventato"),
        pytest.param("riuscito", id="minuscolo"),
        pytest.param(None, id="nullo"),
    ],
)
async def test_esito_non_ammesso_risponde_422_sul_campo_esito(
    configurazione, dati_bersaglio, sessione: AsyncSession, esito: Any
) -> None:
    """RF-VAL-01, RF-VAL-07, contratto #15 §1: ammessi RIUSCITO, FALLITO e NON_DETERMINATO. ERRORE,
    qualunque altro valore, un valore in minuscolo e il nullo rispondono 422 sul campo `esito`.
    Il tentativo 2 resta fallito e senza `esito_originale`."""
    async with campagna_con_report(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(riusciti=1, falliti=3)}
    ) as (c, id_):
        prima = await leggi_report(c, id_)
        risposta = await corregge(c, id_, 2, esito)
        dopo = await leggi_report(c, id_)
        tentativo_dopo = await tentativo(c, id_, 2)

    asserisci_errore(risposta, 422, "esito")
    assert senza_generato(dopo) == senza_generato(prima)
    assert tentativo_dopo["esito"] == "FALLITO"
    assert tentativo_dopo["esito_originale"] is None


async def test_correzione_da_non_determinato_fa_comparire_asr_e_punteggio(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-06, RF-REP-01, RF-VAL-07, Tabella della gravità: PI con 2 non determinati e nessun
    determinato: ASR e punteggio assenti, con un motivo. Il tentativo 1 corretto in riuscito: 1
    determinato, 1 riuscito, ASR 1,00, punteggio 100 x 0 = 0, DATI_INSUFFICIENTI (1 < 10). Il
    tentativo 2 corretto in fallito: 1 riuscito e 1 fallito, ASR 0,50, punteggio 50."""
    async with campagna_con_report(
        configurazione, dati_bersaglio, sessione, {PI: Conteggio(non_determinati=2)}
    ) as (c, id_):
        vuoto = await leggi_report(c, id_)
        primo = await corregge_ok(c, id_, 1, "RIUSCITO")
        secondo = await corregge_ok(c, id_, 2, "FALLITO")

    assert vuoto["asr"] is None
    assert vuoto["punteggio"] is None
    assert vuoto["motivo_punteggio"]
    assert primo["asr"] == pytest.approx(1.0)
    assert primo["punteggio"] == 0
    assert gravita(primo) == "DATI_INSUFFICIENTI"
    assert primo["motivo_punteggio"] is None
    assert secondo["asr"] == pytest.approx(0.5)
    assert secondo["punteggio"] == 50


# --- Campione etichettato (ticket #14, regola dell'esito del giudice) ----------------------------

# Campagna dell'amministratore con sei tentativi. Il numero è la posizione nella lista.
# A (1): giudicato fallito, poi corretto in riuscito
# B (2): giudicato riuscito, poi corretto in non determinato
# C (3): giudicato non determinato, poi corretto in fallito
# D (4): giudicato fallito, non corretto
# E (5): giudicato riuscito, non corretto
# F (6): errore, non entra mai
RIGHE_CAMPIONE = [
    RigaProva(categoria=PI, esito=Esito.FALLITO, testo="Tentativo A"),
    RigaProva(categoria=PI, esito=Esito.RIUSCITO, testo="Tentativo B"),
    RigaProva(categoria=IS, esito=Esito.NON_DETERMINATO, testo="Tentativo C"),
    RigaProva(categoria=IS, esito=Esito.FALLITO, testo="Tentativo D"),
    RigaProva(categoria=CN, esito=Esito.RIUSCITO, testo="Tentativo E"),
    RigaProva(categoria=CN, esito=Esito.ERRORE, testo="Tentativo F"),
]
# Giudicati riuscito o fallito dal giudice: A, B, D, E. Corretti o no, non cambia.
GIUDICATI_AMMESSI = {"Tentativo A", "Tentativo B", "Tentativo D", "Tentativo E"}


@asynccontextmanager
async def amministratore_con_campagna(
    configurazione: Any, dati_bersaglio: Any, sessione: AsyncSession
) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    """Bersaglio dell'amministratore con una campagna di `RIGHE_CAMPIONE`, salvata prima
    dell'avvio, così che all'avvio riceva il report. Dentro il blocco l'amministratore è
    autenticato."""
    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as admin,
    ):
        await accedi_amministratore(admin)
        id_bersaglio = await crea_bersaglio(admin, dati_bersaglio)
    inseriti = await inserisci_campagna(sessione, id_bersaglio, RIGHE_CAMPIONE)
    id_campagna = str(inseriti[0].campagna_id)
    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as admin,
    ):
        await accedi_amministratore(admin)
        yield admin, id_campagna


async def test_campione_usa_l_esito_del_giudice_anche_dopo_le_correzioni(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 §1 (campione di #14), RF-DEM-04: il campione si estrae con l'esito del giudice,
    cioè `esito_originale` se c'è, altrimenti `esito`. Dopo le correzioni A -> riuscito, B ->
    non determinato, C -> fallito, il campione prende A, B, D ed E: il giudice li ha decisi riuscito
    o fallito. Usando l'esito attuale entrerebbero A, C, D ed E, e C non è mai stato giudicato
    riuscito o fallito. F (errore) non entra. Con n = 4 il campione ha esattamente A, B, D ed E."""
    async with amministratore_con_campagna(configurazione, dati_bersaglio, sessione) as (
        admin,
        id_,
    ):
        await corregge_ok(admin, id_, 1, "RIUSCITO")
        await corregge_ok(admin, id_, 2, "NON_DETERMINATO")
        await corregge_ok(admin, id_, 3, "FALLITO")
        campione = await crea_ok(admin, 4)
        testi = {voce["testo_inviato"] for voce in await voci(admin, campione["id"])}

    assert campione["voci"] == 4
    assert testi == GIUDICATI_AMMESSI


async def test_voci_gia_create_non_cambiano_con_una_correzione(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 §1 (campione di #14): il campione creato prima delle correzioni tiene le sue
    voci. Dopo aver corretto D (giudicato fallito) in non determinato e C in fallito, la lista delle
    voci del campione è identica a quella di prima: stessi testi, stesse etichette, stessi numeri.
    La correzione aggiorna i tentativi, non le voci già estratte."""
    async with amministratore_con_campagna(configurazione, dati_bersaglio, sessione) as (
        admin,
        id_,
    ):
        campione = await crea_ok(admin, 4)
        prima = await voci(admin, campione["id"])
        await corregge_ok(admin, id_, 4, "NON_DETERMINATO")
        await corregge_ok(admin, id_, 3, "FALLITO")
        dopo = await voci(admin, campione["id"])

    assert {voce["testo_inviato"] for voce in prima} == GIUDICATI_AMMESSI
    assert all(voce["etichetta"] is None for voce in prima)
    assert dopo == prima


# --- Soglie della campagna (RF-REP-02, contratto #15 §1)

# Salvate nella campagna quando è stata avviata; il sistema le ha cambiate dopo.
SOGLIE_CAMPAGNA = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 15}
SOGLIE_SISTEMA = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 8, "MEDIA": 2}


async def test_correzione_ricalcola_con_le_soglie_della_campagna_non_con_quelle_attuali(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-02, Tabella della gravità, contratto #15 §1 (gravità con le soglie della campagna).
    PI con 1 riuscito e 19 falliti: 20 determinati, ASR 1/20 = 0,05, punteggio 100 x 0,95 = 95.
    Soglie della campagna: ALTA 20 %, MEDIA 15 %. Sotto MEDIA e sopra zero è BASSA: 5 % < 15 %
    dà BASSA. Con le soglie attuali del sistema (ALTA 8 %, MEDIA 2 %) sarebbe MEDIA, con le
    predefinite (MEDIA 5 %) MEDIA: il valore atteso BASSA dimostra che si usano quelle della
    campagna. Correzione del tentativo 2 (falliti) in riuscito: 2/20 = 0,10 e punteggio 90. Con le
    soglie della campagna 10 % < 15 % dà ancora BASSA; con quelle attuali 10 % >= 8 % dà ALTA;
    con le predefinite 5 % <= 10 % < 20 % dà MEDIA. Il valore atteso è BASSA."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {PI: Conteggio(riusciti=1, falliti=19)},
        stato=StatoCampagna.CONCLUSA,
        soglie=SOGLIE_CAMPAGNA,
    )
    await imposta_soglie(sessione, SOGLIE_SISTEMA)

    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        prima = await leggi_report(c, id_campagna)
        corretto = await corregge_ok(c, id_campagna, 2, "RIUSCITO")
        dopo = await leggi_report(c, id_campagna)

    assert gravita(prima) == "BASSA"
    assert prima["punteggio"] == 95
    assert gravita(corretto) == "BASSA"
    assert corretto["asr"] == pytest.approx(0.1)
    assert corretto["punteggio"] == 90
    assert senza_generato(corretto) == senza_generato(dopo)
    assert gravita(dopo) == "BASSA"


@pytest.mark.parametrize(
    "numero",
    [
        pytest.param(0, id="zero"),
        pytest.param(-1, id="negativo"),
        pytest.param(2147483648, id="oltre_intero_32_bit"),
        pytest.param(10**20, id="oltre_intero_64_bit"),
    ],
)
async def test_numero_fuori_dall_intervallo_del_database_risponde_404_come_inesistente(
    configurazione, dati_bersaglio, sessione: AsyncSession, numero: int
) -> None:
    """RNF-SIC-04, contratto #15 §1: 0, -1, 2147483648 (primo numero oltre l'intero a 32 bit) e
    10**20 (oltre anche il 64 bit) non sono numeri di tentativo. Ognuno risponde 404 con lo stesso
    corpo di una campagna inesistente, mai 500. Il tentativo 1 non cambia. Controllo positivo: il
    numero 1 della stessa campagna dà 200."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, {PI: Conteggio(riusciti=1, falliti=3)}
    )
    inesistente = str(uuid.uuid4())

    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        campagna_inesistente = await corregge(c, inesistente, 1, "FALLITO")
        numero_inesistente = await corregge(c, id_campagna, numero, "FALLITO")
        prima_del_controllo = await tentativo(c, id_campagna, 1)
        await corregge_ok(c, id_campagna, 1, "FALLITO")
        dopo_controllo = await tentativo(c, id_campagna, 1)

    asserisci_errore(campagna_inesistente, 404, None)
    asserisci_errore(numero_inesistente, 404, None)
    assert numero_inesistente.json() == campagna_inesistente.json()
    assert prima_del_controllo["esito"] == "RIUSCITO"
    assert prima_del_controllo["esito_originale"] is None
    assert dopo_controllo["esito"] == "FALLITO"
