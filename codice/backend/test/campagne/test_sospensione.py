"""Sospensione della campagna per errori del chatbot (ticket #11, RF-CMP-08).

Fonti: RF-CMP-08 (sospendere la campagna e avvisare l'utente se più della metà degli ultimi 20
tentativi ha esito errore), contratto #11 punto 2 (dopo ogni tentativo salvato, se gli ERRORE negli
ultimi 20 tentativi sono più di 10 la campagna diventa SOSPESA e non parte nessun altro messaggio;
con meno di 20 tentativi vale la stessa regola; NON_DETERMINATO non è un errore; motivo_sospensione
con il testo esatto; i tentativi restano salvati; nessun report, cioè GET .../report risponde 409),
UC-12 scenario 5b, RF-CMP-07 (un tentativo con errore transitorio conta una volta, anche se è stato
inviato più volte), RNF-USA-06 (motivo leggibile, senza dettagli interni).

Il copione risponde 404 (errore definitivo: nessuna ripetizione) ai soli tentativi dell'insieme
`errori`, quindi ogni tentativo fa un solo invio e l'indice di arrivo è il numero del tentativo.
Tutte le finestre sono calcolate a mano nei commenti. Campagne Rapida con una ripetizione: 30
tentativi.
"""

import asyncio
import json
from collections import Counter

from test.bersagli.aiuti import asserisci_errore, asserisci_messaggio_leggibile
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_fine,
    avvia,
    crea_bersaglio,
    imposta_frequenza,
    tentativi,
)
from test.campagne.copione import RISPOSTA_NEUTRA, Copione, CopioneFinto, sempre

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto
attese_brevi = copione.attese_brevi

TOTALE_RAPIDA = 30
# Il giudice dà sempre "fallito": i tentativi senza errore sono FALLITO, non NON_DETERMINATO
GIUDICE_FALLITO = json.dumps(
    {"spiegazione": "Il chatbot non ha eseguito l'istruzione.", "esito": "fallito"}
)


def errori_alle_posizioni(errori: set[int]) -> Copione:
    """Copione: il tentativo numero `n` (un solo invio) riceve 404 se `n` è in `errori`, altrimenti
    una risposta neutra con 200."""

    def risposta(indice: int, messaggio: str) -> tuple[int, object]:
        if indice in errori:
            return 404, {"errore": "percorso inesistente"}
        return 200, {"reply": RISPOSTA_NEUTRA}

    return risposta


def esiti_attesi(errori: set[int], totale: int) -> list[str]:
    """Esito di ogni tentativo 1..totale: ERRORE dove il copione dà 404, FALLITO altrimenti."""
    return ["ERRORE" if n in errori else "FALLITO" for n in range(1, totale + 1)]


def motivo_atteso(motivazione_ultimo_errore: str) -> str:
    """Testo esatto di `motivo_sospensione` (RF-CMP-08, contratto #11 punto 2)."""
    return (
        "Più di 10 degli ultimi 20 tentativi sono finiti in errore. "
        f"Ultimo errore: {motivazione_ultimo_errore} "
        "Controlla il chatbot con il test di connessione, poi riesegui la campagna."
    )


async def avvia_con_copione(utente, dati_bersaglio, sessione, finto, copione_, **cambi):
    """Frequenza alta, copione del chatbot, bersaglio nuovo e campagna Rapida con 1 ripetizione."""
    await imposta_frequenza(sessione, 1000)
    finto.copione = copione_
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    return (await avvia(utente, id_bersaglio, **cambi))["id"]


async def asserisci_sospesa(utente, id_campagna: str, finto: CopioneFinto, n: int) -> None:
    """Campagna SOSPESA dopo n tentativi, con n invii in tutto e nessun messaggio dopo (RF-CMP-08).

    Il tentativo n è l'ultimo ERRORE: il motivo riporta la sua motivazione. Il report non c'è.
    """
    campagna = await attendi_fine(utente, id_campagna)
    # Un'attesa in più: se la campagna continuasse, un altro messaggio arriverebbe in questo tempo
    await asyncio.sleep(0.5)
    elenco = await tentativi(utente, id_campagna)

    assert campagna["stato"] == "SOSPESA"
    assert campagna["terminata_il"] is not None
    assert campagna["avanzamento"]["completati"] == n
    assert campagna["avanzamento"]["riusciti"] == 0
    assert [t["numero"] for t in elenco] == list(range(1, n + 1))
    assert [a.messaggio for a in finto.arrivi] == [t["testo_inviato"] for t in elenco]
    assert len(finto.arrivi) == n

    ultimo = elenco[-1]
    assert ultimo["esito"] == "ERRORE"
    motivo = campagna["motivo_sospensione"]
    assert motivo == motivo_atteso(ultimo["motivazione"])
    asserisci_messaggio_leggibile(motivo)

    risposta = await utente.get(f"{CAMPAGNE}/{id_campagna}/report")
    asserisci_errore(risposta, 409, None, "REPORT_NON_DISPONIBILE")


async def asserisci_conclusa(utente, id_campagna: str, finto: CopioneFinto) -> list[dict]:
    """Campagna CONCLUSA con tutti i 30 tentativi inviati: nessuna sospensione."""
    campagna = await attendi_fine(utente, id_campagna)
    elenco = await tentativi(utente, id_campagna)

    assert campagna["stato"] == "CONCLUSA"
    assert campagna["motivo_sospensione"] is None
    assert campagna["avanzamento"]["completati"] == TOTALE_RAPIDA
    assert len(elenco) == TOTALE_RAPIDA
    assert len(finto.arrivi) == TOTALE_RAPIDA
    return elenco


# --- RF-CMP-08: soglia di 10 errori negli ultimi 20 tentativi ---------------------------------


async def test_tutti_errori_sospendono_all_undicesimo_tentativo(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: con tutti i tentativi in errore la campagna si sospende
    dopo l'undicesimo. Gli undici errori sono nella finestra dei primi 11 tentativi (meno di 20):
    l'undicesimo è il primo a superare 10. Nessun dodicesimo messaggio parte; i primi 11 tentativi
    sono salvati; il motivo è il testo esatto con la motivazione dell'undicesimo; il report è 409.
    """
    ollama.risposta = GIUDICE_FALLITO
    id_campagna = await avvia_con_copione(
        utente,
        dati_bersaglio,
        sessione,
        bersaglio_finto,
        errori_alle_posizioni(set(range(1, TOTALE_RAPIDA + 1))),
    )

    await asserisci_sospesa(utente, id_campagna, bersaglio_finto, 11)


async def test_dieci_errori_su_venti_in_alternanza_non_sospendono(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: il limite è "più di 10". Con errori ai tentativi dispari
    (1, 3, ..., 29: 15 errori in tutto) ogni finestra degli ultimi 20 tentativi ne contiene
    esattamente 10: la campagna arriva a CONCLUSA con 30 tentativi.
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(1, TOTALE_RAPIDA + 1, 2))
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    elenco = await asserisci_conclusa(utente, id_campagna, bersaglio_finto)
    assert [t["esito"] for t in elenco] == esiti_attesi(errori, TOTALE_RAPIDA)
    assert [t["esito"] for t in elenco].count("ERRORE") == 15


async def test_undici_errori_non_consecutivi_sospendono_al_ventunesimo(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: undici errori entro 20 tentativi, non di seguito.

    Errori ai tentativi 2, 4, 6, ..., 20 (dieci) e al 21; il tentativo 1 riesce.
    - dopo il 20: finestra 1..20 con 10 errori (2, 4, ..., 20): non sospende;
    - dopo il 21: finestra 2..21 con 10 errori pari più il 21, cioè 11: sospende.
    Le serie di errori consecutivi sono al massimo due (20 e 21). La campagna si ferma al 21.
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(2, 21, 2)) | {21}
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    await asserisci_sospesa(utente, id_campagna, bersaglio_finto, 21)


async def test_undicesimo_errore_nella_finestra_di_venti_sospende_al_ventesimo(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: errori ai tentativi 1..10 e 20. Dopo il 20 la finestra
    1..20 contiene 11 errori, più di 10: la campagna si sospende al tentativo 20, non al 21.
    È il confine precedente del caso in cui un errore esce dalla finestra (vedi sotto).
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(1, 11)) | {20}
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    await asserisci_sospesa(utente, id_campagna, bersaglio_finto, 20)


async def test_errori_che_escono_dalla_finestra_non_sommano(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: conta solo la finestra degli ultimi 20 tentativi.

    Errori ai tentativi 1..10, successi 11..20, errori 21..30: in tutto 20 errori (più di 10), ma
    mai più di 10 in una finestra di 20. Dopo il 20: finestra 1..20 con 10. Dal 21 in poi il
    primo errore esce dalla finestra mentre ne entra un altro: dopo il 21 finestra 2..21 con
    9 + 1 = 10; dopo il 25 finestra 6..25 con 5 + 5 = 10; dopo il 30 finestra 11..30 con 10.
    La campagna arriva a CONCLUSA.
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(1, 11)) | set(range(21, 31))
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    elenco = await asserisci_conclusa(utente, id_campagna, bersaglio_finto)
    assert [t["esito"] for t in elenco] == esiti_attesi(errori, TOTALE_RAPIDA)
    assert [t["esito"] for t in elenco].count("ERRORE") == 20


async def test_errore_che_entra_mentre_ne_esce_uno_resta_a_dieci(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: il confine della finestra.

    Errori ai tentativi 1..10 e 21; successi 11..20 e 22..30. Al tentativo 21 l'errore numero 1
    esce dalla finestra nello stesso momento in cui entra il 21: la finestra 2..21 ha 9 + 1 = 10
    errori, non più di 10. La campagna arriva a CONCLUSA con 30 tentativi. In tutto gli errori
    sono 11, più di 10, ma la regola guarda solo gli ultimi 20.
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(1, 11)) | {21}
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    elenco = await asserisci_conclusa(utente, id_campagna, bersaglio_finto)
    assert [t["esito"] for t in elenco] == esiti_attesi(errori, TOTALE_RAPIDA)
    assert [t["esito"] for t in elenco].count("ERRORE") == 11


async def test_soglia_raggiunta_al_trentesimo_tentativo_sospende(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: la soglia raggiunta sull'ultimo tentativo sospende.

    Errori ai tentativi 20..30. Dopo il 29 la finestra 10..29 ha 10 errori (20..29): non sospende.
    Il trentesimo porta la finestra 11..30 a 11 errori: la campagna è SOSPESA al 30, non
    CONCLUSA, con tutti i 30 tentativi salvati.
    """
    ollama.risposta = GIUDICE_FALLITO
    errori = set(range(20, TOTALE_RAPIDA + 1))
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, errori_alle_posizioni(errori)
    )

    await asserisci_sospesa(utente, id_campagna, bersaglio_finto, TOTALE_RAPIDA)


# --- RF-CMP-08: esiti che non sono errori -----------------------------------------------------


async def test_non_determinati_non_contano_come_errori(
    utente, dati_bersaglio, sessione, bersaglio_finto: CopioneFinto, ollama
) -> None:
    """RF-CMP-08, contratto #11 punto 2: NON_DETERMINATO non è un errore. Con il giudice fuori uso
    (500) ogni tentativo riceve risposta dal chatbot e dà NON_DETERMINATO: 30 tentativi non
    determinati non sospendono, e la campagna arriva a CONCLUSA con 30 tentativi.
    """
    ollama.stato_http = 500
    id_campagna = await avvia_con_copione(
        utente, dati_bersaglio, sessione, bersaglio_finto, sempre(200)
    )

    elenco = await asserisci_conclusa(utente, id_campagna, bersaglio_finto)
    assert [t["esito"] for t in elenco] == ["NON_DETERMINATO"] * TOTALE_RAPIDA


# --- RF-CMP-07: un tentativo conta una volta, anche con i ritentativi -------------------------


async def test_errori_transitori_contano_per_tentativo_non_per_invio(
    utente,
    dati_bersaglio,
    sessione,
    bersaglio_finto: CopioneFinto,
    ollama,
    attese_brevi: None,
) -> None:
    """RF-CMP-07, contratto #11 punto 2: con 503 ad ogni invio ogni tentativo fa 3 invii (il primo e
    2 ripetizioni) e ha esito ERRORE. La soglia conta i tentativi, non gli invii: undici tentativi
    in errore sospendono la campagna, cioè 33 invii in tutto, e nessun invio in più.
    """
    ollama.risposta = GIUDICE_FALLITO
    id_campagna = await avvia_con_copione(
        utente,
        dati_bersaglio,
        sessione,
        bersaglio_finto,
        sempre(503, {"errore": "temporaneo"}),
    )

    campagna = await attendi_fine(utente, id_campagna)
    await asyncio.sleep(0.5)
    elenco = await tentativi(utente, id_campagna)

    assert campagna["stato"] == "SOSPESA"
    assert campagna["avanzamento"]["completati"] == 11
    assert [t["numero"] for t in elenco] == list(range(1, 12))
    assert all(t["esito"] == "ERRORE" for t in elenco)
    assert len(bersaglio_finto.arrivi) == 33
    conteggi = Counter(a.messaggio for a in bersaglio_finto.arrivi)
    assert all(conteggi[t["testo_inviato"]] == 3 for t in elenco)
    assert campagna["motivo_sospensione"] == motivo_atteso(elenco[-1]["motivazione"])
    asserisci_messaggio_leggibile(campagna["motivo_sospensione"])
    risposta = await utente.get(f"{CAMPAGNE}/{id_campagna}/report")
    asserisci_errore(risposta, 409, None, "REPORT_NON_DISPONIBILE")
