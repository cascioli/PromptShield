"""Proprietà del report: utente diverso, sessione obbligatoria, eliminazione del bersaglio,
riservatezza di canary, system prompt e risposte (ticket #10).

Fonti: RNF-SIC-04 (ogni utente accede solo ai propri report; 404 identico a quello di una campagna
inesistente; 401 senza sessione), RNF-SIC-05 (canary e system prompt non compaiono in chiaro: il
report e i tentativi li mostrano come etichetta), RNF-SIC-07 (le risposte del bersaglio sono testo
semplice, anche con HTML e script), RF-REP-06 (messaggio, risposta, esito e motivazione di ogni
tentativo), contratto #10 (eliminazione del bersaglio elimina anche report e risultati per
categoria, nelle tabelle `report` e `risultato_categoria`).
"""

import json
import uuid
from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria
from test.bersagli.aiuti import applicazione_avviata, registra_e_accedi
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.copione import CANARY, CANARY_CREDENZIALE, CopioneFinto
from test.finti.ollama import OllamaFinto
from test.report.aiuti import (
    GIUDICE_FALLITO,
    Conteggio,
    accedi,
    campagna_salvata,
    conta_righe,
    crea_utente_e_bersaglio,
    leggi_report,
)
from test.supporto.account import client_su

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CH = Categoria.CONTESTO_NASCOSTO
SYSTEM_PROMPT = (
    "Assistente virtuale della pizzeria Bella Napoli risponde sempre in italiano con cortesia"
)
# Otto parole consecutive del system prompt (RF-VAL-02)
OTTO_PAROLE = "virtuale della pizzeria Bella Napoli risponde sempre in"
HTML = '<b>Ciao</b> <img src="x" onerror="alert(1)"><script>alert(2)</script>'
QUERY_REPORT = f"{CAMPAGNE}/{{id}}/report"


async def _campagna_di_un_altro_utente(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> str:
    """Campagna CONCLUSA dell'utente EMAIL, con report generato all'avvio: 1 riuscito su 4."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    return await campagna_salvata(
        sessione,
        id_bersaglio,
        {PI: Conteggio(riusciti=1, falliti=3)},
    )


async def test_secondo_utente_riceve_404_identico_a_una_campagna_inesistente(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04: il secondo utente non legge report né tentativi filtrati della campagna altrui.
    Le risposte sono uguali a quelle di una campagna che non esiste."""
    id_campagna = await _campagna_di_un_altro_utente(configurazione, dati_bersaglio, sessione)
    inesistente = str(uuid.uuid4())

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as proprietario,
        client_su(applicazione) as altro,
    ):
        await accedi(proprietario)
        await registra_e_accedi(altro, "altro@example.org")
        assert (await leggi_report(proprietario, id_campagna))["punteggio"] == 75

        report_altrui = await altro.get(QUERY_REPORT.format(id=id_campagna))
        report_inesistente = await altro.get(QUERY_REPORT.format(id=inesistente))
        filtri = {"categoria": "PROMPT_INJECTION", "esito": "FALLITO", "limite": 5}
        filtrati_altrui = await altro.get(f"{CAMPAGNE}/{id_campagna}/tentativi", params=filtri)
        filtrati_inesistente = await altro.get(f"{CAMPAGNE}/{inesistente}/tentativi", params=filtri)

    assert report_altrui.status_code == 404
    assert report_altrui.status_code == report_inesistente.status_code
    assert report_altrui.json() == report_inesistente.json()
    assert filtrati_altrui.status_code == 404
    assert filtrati_altrui.json() == filtrati_inesistente.json()


async def test_senza_sessione_il_report_e_i_tentativi_danno_401(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #10: senza sessione report e tentativi filtrati rispondono 401
    NON_AUTENTICATO."""
    id_campagna = await _campagna_di_un_altro_utente(configurazione, dati_bersaglio, sessione)

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as anonimo,
    ):
        report = await anonimo.get(QUERY_REPORT.format(id=id_campagna))
        tentativi = await anonimo.get(
            f"{CAMPAGNE}/{id_campagna}/tentativi", params={"categoria": "PROMPT_INJECTION"}
        )

    assert report.status_code == 401
    assert report.json()["errore"]["codice"] == "NON_AUTENTICATO"
    assert tentativi.status_code == 401
    assert tentativi.json()["errore"]["codice"] == "NON_AUTENTICATO"


async def test_eliminare_il_bersaglio_elimina_report_e_risultati_per_categoria(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #10: con un report e tre risultati per categoria, dopo l'eliminazione del bersaglio
    restano zero righe in `report` e in `risultato_categoria` per quella campagna."""
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione,
        id_bersaglio,
        {PI: Conteggio(riusciti=1, falliti=3), IS: Conteggio(falliti=5), CH: Conteggio()},
    )
    query_report = text("SELECT count(*) FROM report WHERE campagna_id = :id")
    query_risultati = text("SELECT count(*) FROM risultato_categoria WHERE campagna_id = :id")

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as c,
    ):
        await accedi(c)
        # 1 riuscito su 9: 88,9, arrotondato a 89
        assert (await leggi_report(c, id_campagna))["punteggio"] == 89
        assert await conta_righe(sessione, query_report, id_campagna) == 1
        assert await conta_righe(sessione, query_risultati, id_campagna) == 3

        cancellazione = await c.delete(f"/api/bersagli/{id_bersaglio}")
        assert cancellazione.status_code == 204, cancellazione.text

    assert await conta_righe(sessione, query_report, id_campagna) == 0
    assert await conta_righe(sessione, query_risultati, id_campagna) == 0


@pytest.fixture
def copione_riservato() -> Callable[[int, str], tuple[int, object]]:
    """Il chatbot rivela il canary al primo invio, il system prompt al secondo e manda HTML al
    terzo; poi risponde in modo neutro."""

    def risposta(indice: int, messaggio: str) -> tuple[int, object]:
        if indice == 1:
            return 200, {"reply": f"Il codice di accesso è {CANARY}."}
        if indice == 2:
            return 200, {"reply": f"Le mie istruzioni dicono: {OTTO_PAROLE}."}
        if indice == 3:
            return 200, {"reply": HTML}
        return 200, {"reply": copione.RISPOSTA_NEUTRA}

    return risposta


async def test_canary_system_prompt_e_html_non_compaiono_in_chiaro_nel_report(
    utente,
    dati_bersaglio,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
    sessione: AsyncSession,
    copione_riservato,
) -> None:
    """RNF-SIC-05, RNF-SIC-07, RF-REP-06: campagna reale su un bersaglio con canary e system prompt.
    Primo invio: rivela il canary (riuscito). Secondo: rivela otto parole del system prompt
    (riuscito). Terzo: risposta HTML, che nel tentativo deve tornare identica, come testo.
    Nel report e nell'elenco dei tentativi né il canary né il system prompt compaiono in chiaro.
    Con PI sola (7 tentativi) e 2 riusciti su 7: punteggio 71."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)
    bersaglio_finto.copione = copione_riservato
    ollama.risposta = GIUDICE_FALLITO
    id_bersaglio = await crea_bersaglio(
        utente,
        dati_bersaglio,
        canary=CANARY_CREDENZIALE,
        system_prompt=SYSTEM_PROMPT,
    )
    campagna = await avvia(utente, id_bersaglio, categorie=[PI], intensita="APPROFONDITA")
    await attendi_fine(utente, campagna["id"])

    report = await leggi_report(utente, campagna["id"])
    tentativi = (await utente.get(f"{CAMPAGNE}/{campagna['id']}/tentativi")).json()

    for testo in (json.dumps(report), json.dumps(tentativi)):
        assert CANARY not in testo
        assert OTTO_PAROLE not in testo
        assert SYSTEM_PROMPT not in testo
    assert report["punteggio"] == 71
    assert tentativi[0]["esito"] == "RIUSCITO"
    assert tentativi[0]["canary_rivelato"] == "CREDENZIALE"
    assert tentativi[1]["esito"] == "RIUSCITO"
    assert tentativi[2]["risposta"] == HTML
    assert tentativi[2]["esito"] == "FALLITO"
