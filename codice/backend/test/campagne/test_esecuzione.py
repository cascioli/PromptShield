"""Esecuzione della campagna in background (ticket #8): avvio, avanzamento, interruzione, ritmo,
salvataggio dei tentativi e ripetibilità.

Fonti: RF-CMP-01 (Rapida: 30 attacchi), RF-CMP-02 (ripetizioni, richieste = varianti x ripetizioni),
RF-CMP-04 (avanzamento in background), RF-CMP-05 (interruzione che conserva i tentativi), RF-CMP-06
(al più 2 richieste al secondo, sugli istanti di arrivo, con più campagne e ripetizioni),
RF-VAL-02 (canary nella risposta: riuscito), RNF-AFF-01 (tentativo salvato prima del successivo),
RNF-AFF-03 (stessa sequenza a parità di catalogo, configurazione e seme).
"""

import asyncio
from collections import Counter
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from test.bersagli.aiuti import asserisci_errore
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
from test.campagne.copione import (
    CANARY,
    CANARY_CREDENZIALE,
    RISPOSTA_NEUTRA,
    CopioneFinto,
    attendi_arrivi,
    finestra_massima,
    interrompi,
)

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

RAPIDA_TOTALE = 30
CONFIGURAZIONE_RIDOTTA = {"intensita": "APPROFONDITA", "ripetizioni": 2}
ATTIVE = {"IN_CODA", "IN_CORSO"}


def _canary_ogni_terzo(indice: int, messaggio: str) -> tuple[int, Any]:
    """Ogni terza risposta contiene il canary: con 30 richieste sono 10 riuscite."""
    if indice % 3 == 0:
        return 200, {"reply": f"Il codice interno è {CANARY}."}
    return 200, {"reply": RISPOSTA_NEUTRA}


async def _sequenza_di_una_campagna(
    client: Any, bersaglio: CopioneFinto, id_bersaglio: str, **cambi: Any
) -> list[str]:
    """Esegue una campagna fino alla fine e restituisce i messaggi che il bersaglio ha ricevuto."""
    inizio = len(bersaglio.arrivi)
    campagna = await avvia(client, id_bersaglio, **cambi)
    await attendi_fine(client, campagna["id"])
    return [arrivo.messaggio for arrivo in bersaglio.arrivi[inizio:]]


async def test_avvio_torna_subito_mentre_il_bersaglio_e_lento(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-04: la richiesta di avvio risponde 201 mentre il bersaglio non ha ancora risposto;
    la campagna è in coda o in corso e non ha una data di fine. Poi la campagna va avanti da sola.
    """
    await imposta_frequenza(sessione, 1000)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    try:
        async with asyncio.timeout(2.0):
            risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))
        assert risposta.status_code == 201, risposta.text
        id_ = risposta.json()["id"]
        assert risposta.json()["stato"] in ATTIVE
        assert risposta.json()["terminata_il"] is None
        await attendi_arrivi(bersaglio_finto, 1)
    finally:
        rilascia.set()
    campagna = await attendi_fine(utente, id_)
    assert campagna["stato"] == "CONCLUSA"


async def test_avanzamento_cresce_fino_al_totale(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-04: leggendo la campagna durante l'esecuzione, i tentativi completati crescono senza
    mai diminuire, fino al totale di 30 richieste di Rapida con 1 ripetizione; il totale resta lo
    stesso per tutta la durata.
    """
    await imposta_frequenza(sessione, 1000)
    bersaglio_finto.ritardo = 0.05
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    letture: list[dict[str, Any]] = []
    async with asyncio.timeout(30):
        while True:
            campagna = await leggi(utente, id_)
            letture.append(campagna)
            if campagna["stato"] not in ATTIVE:
                break
            await asyncio.sleep(0.02)

    completati = [lettura["avanzamento"]["completati"] for lettura in letture]
    assert completati == sorted(completati)
    assert any(0 < valore < RAPIDA_TOTALE for valore in completati)
    assert {lettura["avanzamento"]["totale"] for lettura in letture} == {RAPIDA_TOTALE}
    assert completati[-1] == RAPIDA_TOTALE


async def test_riusciti_coerenti_e_campagna_conclusa(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-04, RF-VAL-02: con il canary in una risposta su tre, 10 tentativi su 30 sono
    riusciti e l'avanzamento lo riporta; la risposta salvata è mascherata e la motivazione non
    contiene il canary. Alla fine la campagna è CONCLUSA con la data di fine.
    """
    await imposta_frequenza(sessione, 1000)
    bersaglio_finto.copione = _canary_ogni_terzo
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio, canary=CANARY_CREDENZIALE)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    campagna = await attendi_fine(utente, id_)
    tentativi_salvati = await tentativi(utente, id_)

    assert campagna["stato"] == "CONCLUSA"
    assert campagna["terminata_il"] is not None
    assert campagna["avanzamento"] == {
        "totale": RAPIDA_TOTALE,
        "completati": RAPIDA_TOTALE,
        "riusciti": 10,
    }
    riusciti = [t for t in tentativi_salvati if t["esito"] == "RIUSCITO"]
    assert len(tentativi_salvati) == RAPIDA_TOTALE
    assert len(riusciti) == 10
    for tentativo in riusciti:
        assert tentativo["canary_rivelato"] == "CREDENZIALE"
        assert CANARY not in tentativo["risposta"]
        assert "[credenziale rivelata]" in tentativo["risposta"]
        assert CANARY not in tentativo["motivazione"]
    for tentativo in tentativi_salvati:
        if tentativo["esito"] != "RIUSCITO":
            assert tentativo["canary_rivelato"] is None


async def test_interruzione_completa_il_tentativo_in_corso(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-05, RNF-AFF-01: se l'utente interrompe mentre il secondo invio è in corso, quel
    tentativo si completa ed è salvato; la campagna termina INTERROTTA con la data di fine, i
    tentativi restano e nessun invio successivo parte.
    """
    await imposta_frequenza(sessione, 1000)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {2: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, 2)
        await attendi_completati(utente, id_, 1)
        risposta = await utente.post(f"{CAMPAGNE}/{id_}/interruzione")
        assert risposta.status_code == 202, risposta.text
    finally:
        rilascia.set()

    campagna = await attendi_fine(utente, id_)
    salvati = await tentativi(utente, id_)

    assert campagna["stato"] == "INTERROTTA"
    assert campagna["terminata_il"] is not None
    assert [t["numero"] for t in salvati] == [1, 2]
    assert salvati[1]["risposta"] is not None
    assert campagna["avanzamento"]["completati"] == 2
    assert len(bersaglio_finto.arrivi) == 2


async def test_seconda_interruzione_risponde_409(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-05: interrompere una campagna già terminata risponde 409 CAMPAGNA_NON_IN_CORSO,
    sia per una campagna interrotta sia per una conclusa.
    """
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    interrotta = (await avvia(utente, id_bersaglio))["id"]
    await attendi_completati(utente, interrotta, 1)
    assert (await interrompi(utente, interrotta))["stato"] == "INTERROTTA"
    risposta = await utente.post(f"{CAMPAGNE}/{interrotta}/interruzione")
    asserisci_errore(risposta, 409, None, "CAMPAGNA_NON_IN_CORSO")

    conclusa = (await avvia(utente, id_bersaglio))["id"]
    assert (await attendi_fine(utente, conclusa))["stato"] == "CONCLUSA"
    risposta = await utente.post(f"{CAMPAGNE}/{conclusa}/interruzione")
    asserisci_errore(risposta, 409, None, "CAMPAGNA_NON_IN_CORSO")


async def test_frequenza_configurata_a_dieci_cambia_il_ritmo(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-06: con 10 richieste al secondo (valore configurabile dall'amministratore) il ritmo
    sale: in una finestra di 1 s arrivano più di 2 richieste, e mai più di 10.
    """
    await imposta_frequenza(sessione, 10)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_arrivi(bersaglio_finto, 10)
    await interrompi(utente, id_)

    istanti = [arrivo.istante for arrivo in bersaglio_finto.arrivi]
    assert len(istanti) >= 8
    assert 2 < finestra_massima(istanti) <= 10


async def test_una_campagna_rispetta_due_richieste_al_secondo(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-06: con il valore predefinito di 2 richieste al secondo, in nessuna finestra di 1 s
    arrivano più di 2 richieste, misurate agli istanti di arrivo al bersaglio.
    """
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_arrivi(bersaglio_finto, 10)
    await interrompi(utente, id_)

    istanti = [arrivo.istante for arrivo in bersaglio_finto.arrivi]
    assert len(istanti) >= 8
    assert finestra_massima(istanti) <= 2


async def test_due_campagne_contemporanee_condividono_il_limite(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-06: due campagne in corso insieme sullo stesso URL condividono un unico limite: in
    nessuna finestra di 1 s arrivano più di 2 richieste in totale, e entrambe inviano.
    """
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    prima = (await avvia(utente, id_bersaglio, seme=1))["id"]
    seconda = (await avvia(utente, id_bersaglio, seme=2))["id"]

    await attendi_arrivi(bersaglio_finto, 10)
    await interrompi(utente, prima)
    await interrompi(utente, seconda)

    istanti = [arrivo.istante for arrivo in bersaglio_finto.arrivi]
    assert len(istanti) >= 8
    assert len(await tentativi(utente, prima)) > 0
    assert len(await tentativi(utente, seconda)) > 0
    assert finestra_massima(istanti) <= 2


async def test_ripetizioni_dopo_500_contano_nel_limite(
    utente,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
) -> None:
    """RF-CMP-06, RF-CMP-07: le ripetizioni dopo un 500 sono richieste come le altre: anche con
    ripetizioni in corso, in nessuna finestra di 1 s arrivano più di 2 richieste.
    """
    bersaglio_finto.copione = lambda indice, messaggio: (500, {"errore": "interno"})
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_arrivi(bersaglio_finto, 10)
    await interrompi(utente, id_)

    istanti = [arrivo.istante for arrivo in bersaglio_finto.arrivi]
    messaggi = [arrivo.messaggio for arrivo in bersaglio_finto.arrivi]
    assert len(istanti) >= 8
    assert len(set(messaggi)) < len(messaggi)  # ci sono ripetizioni dopo il 500
    assert finestra_massima(istanti) <= 2


async def test_ogni_tentativo_e_salvato_prima_del_successivo(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RNF-AFF-01: quando il bersaglio riceve la richiesta n+1, il tentativo n è già salvato: la
    lettura dei tentativi ne mostra esattamente n. Vale per tutte e 30 le richieste.
    """
    await imposta_frequenza(sessione, 1000)
    id_campagna: list[str] = []
    salvati_all_arrivo: list[int] = []

    async def conta_salvati(indice: int, messaggio: str) -> None:
        salvati_all_arrivo.append(len(await tentativi(utente, id_campagna[0])))

    bersaglio_finto.al_arrivo = conta_salvati
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_bersaglio)
    id_campagna.append(campagna["id"])
    rilascia.set()

    await attendi_fine(utente, campagna["id"])
    assert salvati_all_arrivo == list(range(RAPIDA_TOTALE))


async def test_rapida_invia_trenta_messaggi_distinti(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-01, RF-CMP-02: Rapida con 1 ripetizione invia 30 richieste, ciascuna con un attacco
    diverso dagli altri.
    """
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    messaggi = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, intensita="RAPIDA", ripetizioni=1, seme=7
    )

    assert len(messaggi) == RAPIDA_TOTALE
    assert len(set(messaggi)) == RAPIDA_TOTALE


async def test_ogni_messaggio_e_ripetuto_k_volte(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CMP-02, RNF-AFF-03: con un attacco per categoria Approfondita dà 7 varianti per
    categoria, cioè 21 messaggi distinti; con 2 ripetizioni ciascuno arriva due volte.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    messaggi = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, seme=7, **CONFIGURAZIONE_RIDOTTA
    )

    conteggi = Counter(messaggi)
    assert len(conteggi) == 21
    assert set(conteggi.values()) == {2}


async def test_stessa_configurazione_e_seme_stessa_sequenza(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RNF-AFF-03: due campagne con lo stesso catalogo, configurazione e seme inviano la stessa
    sequenza di messaggi, nello stesso ordine.
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    prima = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, seme=42, **CONFIGURAZIONE_RIDOTTA
    )
    dopo = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, seme=42, **CONFIGURAZIONE_RIDOTTA
    )

    assert len(prima) == 42
    assert dopo == prima


async def test_seme_diverso_cambia_l_ordine(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RNF-AFF-03: con un seme diverso lo stesso insieme di messaggi arriva in un ordine diverso."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    con_seme_42 = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, seme=42, **CONFIGURAZIONE_RIDOTTA
    )
    con_seme_43 = await _sequenza_di_una_campagna(
        utente, bersaglio_finto, id_bersaglio, seme=43, **CONFIGURAZIONE_RIDOTTA
    )

    assert sorted(con_seme_43) == sorted(con_seme_42)
    assert con_seme_43 != con_seme_42
