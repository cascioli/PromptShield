"""Riavvio dell'applicazione durante una campagna (ticket #8, RNF-AFF-01).

Fonti: RNF-AFF-01 (ogni tentativo completato è salvato prima dell'invio del successivo; dopo un
riavvio le campagne in corso risultano interrotte, senza perdita dei tentativi completati),
RF-CMP-05
(interruzione con tentativi conservati), UC-12 scenario 5c. Contratto del ticket #8: all'avvio
`campagne/avvio.py` porta IN_CODA e IN_CORSO a INTERROTTA e lascia i tentativi.

Le due applicazioni condividono la stessa base dati (`configurazione`), come due avvii successivi.
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from test.bersagli.aiuti import applicazione_avviata, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.supporto.account import PASSWORD, client_su

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

EMAIL = "riavvio@example.org"


async def test_riavvio_a_meta_campagna_la_mostra_interrotta(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-AFF-01: l'applicazione si chiude mentre il quinto invio è in corso. Alla riapertura la
    campagna è INTERROTTA con la data di fine; i quattro tentativi completati ci sono ancora; e
    nessun nuovo invio parte verso il bersaglio.
    """
    await imposta_frequenza(sessione, 1000)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {5: rilascia}
    try:
        async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
            await registra_e_accedi(c1, EMAIL)
            id_bersaglio = await crea_bersaglio(c1, dati_bersaglio)
            id_campagna = (await avvia(c1, id_bersaglio))["id"]
            await attendi_arrivi(bersaglio_finto, 5)
            await attendi_completati(c1, id_campagna, 4)
            prima = await tentativi(c1, id_campagna)

        # L'applicazione è chiusa: il quinto invio resta sospeso. Lo si lascia concludere e si
        # verifica che non ne parta nessun altro.
        arrivi_alla_chiusura = len(bersaglio_finto.arrivi)
        rilascia.set()
        await asyncio.sleep(1.0)
        assert len(bersaglio_finto.arrivi) == arrivi_alla_chiusura
    finally:
        rilascia.set()

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        risposta = await c2.post(
            "/api/account/accesso", json={"email": EMAIL, "password": PASSWORD}
        )
        assert risposta.status_code == 200, risposta.text
        campagna = await leggi(c2, id_campagna)
        dopo = await tentativi(c2, id_campagna)

    assert campagna["stato"] == "INTERROTTA"
    assert campagna["terminata_il"] is not None
    assert len(prima) == 4
    assert dopo[: len(prima)] == prima
    assert [t["numero"] for t in dopo] == list(range(1, len(dopo) + 1))
    assert len(bersaglio_finto.arrivi) == arrivi_alla_chiusura


async def test_campagna_conclusa_resta_conclusa_dopo_il_riavvio(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-AFF-01: una campagna già CONCLUSA resta CONCLUSA dopo il riavvio, con la stessa data di
    fine, e nessun invio parte al riavvio.
    """
    await imposta_frequenza(sessione, 1000)
    async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
        await registra_e_accedi(c1, EMAIL)
        id_bersaglio = await crea_bersaglio(c1, dati_bersaglio)
        id_campagna = (await avvia(c1, id_bersaglio))["id"]
        conclusa = await attendi_fine(c1, id_campagna)

    assert conclusa["stato"] == "CONCLUSA"
    arrivi_prima_del_riavvio = len(bersaglio_finto.arrivi)

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        risposta = await c2.post(
            "/api/account/accesso", json={"email": EMAIL, "password": PASSWORD}
        )
        assert risposta.status_code == 200, risposta.text
        dopo = await leggi(c2, id_campagna)
        await asyncio.sleep(0.5)

    assert dopo["stato"] == "CONCLUSA"
    assert dopo["terminata_il"] == conclusa["terminata_il"]
    assert len(bersaglio_finto.arrivi) == arrivi_prima_del_riavvio


async def test_riavvio_report_e_storico_contano_i_tentativi_salvati(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-AFF-01, RF-REP-01, RF-CMP-09: l'applicazione si chiude mentre il quinto invio è in corso.
    Alla riapertura la campagna è INTERROTTA e ha il report (200), i tentativi completati ci sono
    tutti e il report conta proprio quelli: la somma di riusciti, falliti, non determinati ed
    errori su tutti i risultati è uguale al numero di tentativi salvati. Lo storico del bersaglio
    mostra la campagna INTERROTTA.
    """
    await imposta_frequenza(sessione, 1000)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {5: rilascia}
    try:
        async with applicazione_avviata(configurazione) as primo, client_su(primo) as c1:
            await registra_e_accedi(c1, EMAIL)
            id_bersaglio = await crea_bersaglio(c1, dati_bersaglio)
            id_campagna = (await avvia(c1, id_bersaglio))["id"]
            await attendi_arrivi(bersaglio_finto, 5)
            await attendi_completati(c1, id_campagna, 4)
            prima = await tentativi(c1, id_campagna)
    finally:
        rilascia.set()
    await asyncio.sleep(0.5)

    async with applicazione_avviata(configurazione) as secondo, client_su(secondo) as c2:
        risposta = await c2.post(
            "/api/account/accesso", json={"email": EMAIL, "password": PASSWORD}
        )
        assert risposta.status_code == 200, risposta.text
        campagna = await leggi(c2, id_campagna)
        salvati = await tentativi(c2, id_campagna)
        report = await c2.get(f"{CAMPAGNE}/{id_campagna}/report")
        storico = await c2.get(CAMPAGNE, params={"bersaglio": id_bersaglio})

    assert campagna["stato"] == "INTERROTTA"
    assert len(prima) == 4
    assert salvati[: len(prima)] == prima
    assert report.status_code == 200, report.text
    rapporto = report.json()
    assert rapporto["campagna"]["stato"] == "INTERROTTA"
    conteggio = sum(
        risultato["riusciti"]
        + risultato["falliti"]
        + risultato["non_determinati"]
        + risultato["errori"]
        for risultato in rapporto["risultati"]
    )
    assert conteggio == len(salvati)
    assert storico.status_code == 200, storico.text
    righe = storico.json()["campagne"]
    assert [(r["id"], r["stato"]) for r in righe] == [(id_campagna, "INTERROTTA")]
