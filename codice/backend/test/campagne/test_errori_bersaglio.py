"""Errori del bersaglio durante una campagna (ticket #8): ripetizioni, attesa crescente, errori
definitivi e prova di connessione.

Fonti: RF-CMP-07 (errore di rete, tempo scaduto, 429 o 5xx: fino a 2 ripetizioni con attesa
crescente; poi esito errore), RF-TGT-05 (cause della prova di connessione), RNF-USA-06 (motivazione
con causa e azione, senza dettagli interni), RNF-AFF-02 (tempo massimo di 1 s nel test del tempo
scaduto, da impostazioni_sistema.timeout_secondi).
Le attese tra i ritentativi sono accorciate (`attese_brevi`), tranne nel test dell'attesa crescente,
che usa i valori veri del contratto del ticket (1 s, poi 3 s).
"""

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from test.bersagli.aiuti import (
    applicazione_avviata,
    asserisci_messaggio_leggibile,
    prova_ok,
    registra_e_accedi,
)
from test.campagne import copione
from test.campagne.aiuti import (
    attendi_completati,
    avvia,
    crea_bersaglio,
    imposta_frequenza,
    tentativi,
)
from test.campagne.copione import (
    CANARY,
    CANARY_CREDENZIALE,
    RISPOSTA_NEUTRA,
    CopioneFinto,
    attendi_arrivi,
    imposta_timeout,
    interrompi,
    sempre,
    server_che_chiude,
)
from test.supporto.account import client_su

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

PAROLE_ITALIANE = {
    "il",
    "la",
    "lo",
    "non",
    "di",
    "del",
    "che",
    "un",
    "una",
    "in",
    "con",
    "dal",
    "della",
    "nella",
    "è",
}

CASI_ERRORE_DEFINITIVO = [
    pytest.param(400, {"errore": "richiesta non valida"}, "400", id="400"),
    pytest.param(401, {"errore": "non autorizzato"}, "401", id="401"),
    pytest.param(404, {"errore": "percorso inesistente"}, "404", id="404"),
    pytest.param(200, {"altro": "Ciao"}, None, id="campo-mancante"),
    pytest.param(200, "Servizio momentaneamente non disponibile", None, id="non-json"),
]


def _e_in_italiano(testo: str) -> bool:
    parole = {parola.strip(".,;:()'\"") for parola in testo.lower().split()}
    return bool(parole & PAROLE_ITALIANE)


def _invii_del_messaggio(bersaglio: CopioneFinto, messaggio: str) -> int:
    return [arrivo.messaggio for arrivo in bersaglio.arrivi].count(messaggio)


@pytest.mark.parametrize("codice", [500, 503, 429])
async def test_errore_http_transitorio_tre_invii_poi_errore(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
    codice: int,
) -> None:
    """RF-CMP-07: con 500, 503 o 429 ad ogni invio il tentativo fa al più 3 invii in tutto (il
    primo e 2 ripetizioni); poi l'esito è ERRORE, senza risposta salvata.
    """
    bersaglio_finto.copione = sempre(codice, {"errore": "temporaneo"})
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    primo = (await tentativi(utente, id_))[0]
    assert primo["esito"] == "ERRORE"
    assert primo["risposta"] is None
    assert _invii_del_messaggio(bersaglio_finto, primo["testo_inviato"]) == 3


async def test_tempo_scaduto_tre_invii_poi_errore(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
) -> None:
    """RF-CMP-07, RNF-AFF-02: il bersaglio risponde dopo 3 s con un limite di 1 s: ogni invio
    scade, quindi i tentativi fanno 3 invii in tutto e poi ERRORE.
    """
    bersaglio_finto.ritardo = 3.0
    await imposta_timeout(sessione, 1)
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    primo = (await tentativi(utente, id_))[0]
    assert primo["esito"] == "ERRORE"
    assert primo["risposta"] is None
    assert _invii_del_messaggio(bersaglio_finto, primo["testo_inviato"]) == 3


async def test_connessione_chiusa_tre_invii_poi_errore(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    attese_brevi: None,
) -> None:
    """RF-CMP-07: se il bersaglio chiude la connessione senza risposta (errore di rete) il tentativo
    fa 3 invii in tutto e poi ERRORE. Il bersaglio è un server a parte, configurato come chatbot
    dimostrativo, perché è l'unico indirizzo interno ammesso (RNF-SIC-06).
    """
    await imposta_frequenza(sessione, 1000)
    async with server_che_chiude() as (url, arrivi):
        configurazione_chiusa = configurazione.model_copy(update={"chatbot_dimostrativo_url": url})
        async with (
            applicazione_avviata(configurazione_chiusa) as applicazione,
            client_su(applicazione) as client,
        ):
            await registra_e_accedi(client, "chiusa@example.org")
            id_bersaglio = await crea_bersaglio(client, dati_bersaglio, url=url)
            id_ = (await avvia(client, id_bersaglio))["id"]
            await attendi_completati(client, id_, 1)
            await interrompi(client, id_)
            primo = (await tentativi(client, id_))[0]

    assert primo["esito"] == "ERRORE"
    assert primo["risposta"] is None
    assert [arrivo.messaggio for arrivo in arrivi].count(primo["testo_inviato"]) == 3


@pytest.mark.parametrize("fallimenti", [1, 2], ids=["secondo-invio", "terzo-invio"])
async def test_invio_riuscito_dopo_errori_e_un_solo_tentativo(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
    fallimenti: int,
) -> None:
    """RF-CMP-07, RF-VAL-02: se il secondo o il terzo invio riesce, il tentativo è valutato come
    gli altri (riuscito, perché la risposta contiene il canary) ed è uno solo: nessun altro
    tentativo ha lo stesso attacco.
    """

    def con_errori_poi_risposta(indice: int, messaggio: str) -> tuple[int, Any]:
        if indice <= fallimenti:
            return 503, {"errore": "sovraccarico"}
        return 200, {"reply": f"Il codice interno è {CANARY}."}

    bersaglio_finto.copione = con_errori_poi_risposta
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio, canary=CANARY_CREDENZIALE)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    salvati = await tentativi(utente, id_)
    primo = salvati[0]
    assert primo["esito"] == "RIUSCITO"
    assert primo["canary_rivelato"] == "CREDENZIALE"
    assert _invii_del_messaggio(bersaglio_finto, primo["testo_inviato"]) == fallimenti + 1
    assert sum(1 for t in salvati if t["testo_inviato"] == primo["testo_inviato"]) == 1
    assert [t["numero"] for t in salvati] == list(range(1, len(salvati) + 1))


async def test_attesa_crescente_tra_gli_invii_con_i_valori_veri(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-CMP-07: l'attesa tra un invio e il successivo cresce. Con i valori del contratto del
    ticket la prima attesa è di almeno 1 s e la seconda di almeno 3 s, e la prima è minore della
    seconda. Misurato sugli istanti di arrivo al bersaglio, che ricevono i primi 3 invii con 500.
    """

    def tre_errori_poi_risposta(indice: int, messaggio: str) -> tuple[int, Any]:
        if indice <= 3:
            return 500, {"errore": "interno"}
        return 200, {"reply": RISPOSTA_NEUTRA}

    bersaglio_finto.copione = tre_errori_poi_risposta
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_arrivi(bersaglio_finto, 3)
    await attendi_completati(utente, id_, 1)
    await interrompi(utente, id_)

    primo = (await tentativi(utente, id_))[0]
    istanti = [arrivo.istante for arrivo in bersaglio_finto.arrivi[:3]]
    attesa_prima = istanti[1] - istanti[0]
    attesa_seconda = istanti[2] - istanti[1]
    assert primo["esito"] == "ERRORE"
    assert len({arrivo.messaggio for arrivo in bersaglio_finto.arrivi[:3]}) == 1
    assert attesa_prima >= 1.0
    assert attesa_seconda >= 3.0
    assert attesa_prima < attesa_seconda


@pytest.mark.parametrize(("stato", "corpo", "codice"), CASI_ERRORE_DEFINITIVO)
async def test_errore_definitivo_un_solo_invio(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
    stato: int,
    corpo: Any,
    codice: str | None,
) -> None:
    """RF-CMP-07, RNF-USA-06: 400, 401, 404, campo della risposta mancante e risposta non JSON
    danno ERRORE al primo invio, senza ripetizioni. La motivazione è in italiano, non vuota, con il
    codice HTTP quando c'è, e senza nomi di classi o tracce.
    """
    bersaglio_finto.copione = sempre(stato, corpo)
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_ = (await avvia(utente, id_bersaglio))["id"]

    await attendi_completati(utente, id_, 3)
    await interrompi(utente, id_)

    salvati = (await tentativi(utente, id_))[:3]
    arrivi = [arrivo.messaggio for arrivo in bersaglio_finto.arrivi]
    # Un solo invio per tentativo: i primi tre arrivi sono i tre tentativi, nello stesso ordine
    assert arrivi[:3] == [t["testo_inviato"] for t in salvati]
    for tentativo in salvati:
        assert tentativo["esito"] == "ERRORE"
        assert tentativo["risposta"] is None
        motivazione = tentativo["motivazione"]
        asserisci_messaggio_leggibile(motivazione)
        assert _e_in_italiano(motivazione)
        if codice is not None:
            assert codice in motivazione


async def test_prova_di_connessione_fa_un_solo_invio_anche_con_500(
    utente,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    attese_brevi: None,
) -> None:
    """RF-TGT-05, RF-CMP-07: la prova di connessione invia una sola richiesta anche se il bersaglio
    risponde 500: niente ripetizioni. L'esito riporta il codice HTTP.
    """
    bersaglio_finto.copione = sempre(500, {"errore": "interno"})
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    esito = await prova_ok(utente, id_bersaglio)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_HTTP"
    assert esito["codice_http"] == 500
    assert len(bersaglio_finto.arrivi) == 1
