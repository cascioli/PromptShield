"""Riesecuzione di una campagna con la stessa configurazione (ticket #11, punto 3).

Fonti: RF-CMP-10 (rieseguire una campagna con la stessa configurazione, per verificare l'effetto
delle correzioni), RNF-AFF-03 (a parità di catalogo, configurazione e seme la sequenza dei
messaggi inviati è identica), RF-CAT-04 (la campagna usa la versione del catalogo corrente),
RF-CMP-03 (il limite giornaliero vale anche per la riesecuzione), RF-CMP-08 (una campagna
sospesa si riesegue, UC-15), RF-CMP-05 e UC-14 (una campagna interrotta si riesegue), UML scheda
UC-12 scenario 5b e riga 512 (la riesecuzione vale anche per le campagne sospese), UML UC-15 (la
riesecuzione copia la configurazione della campagna), contratto del ticket #11 punto 3: 201 con
DettaglioCampagna di una campagna nuova sullo stesso bersaglio, con le stesse categorie,
intensità, ripetizioni e seme e la versione del catalogo corrente; la campagna di partenza non
cambia; audit AVVIO_CAMPAGNA; campagna altrui o inesistente: 404; senza sessione: 401."""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.audit.modelli import VoceAudit
from promptshield.campagne.modelli import Campagna
from promptshield.enumerazioni import StatoCampagna
from promptshield.impostazioni.modelli import ImpostazioniSistema
from test.bersagli.aiuti import aggiorna_ok, id_utente
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.campagne.copione import CANARY, CANARY_CREDENZIALE, CopioneFinto, interrompi
from test.finti.ollama import OllamaFinto
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto

GIUDICE_FALLITO = '{"spiegazione": "ok", "esito": "fallito"}'
# Tempo simulato dei test: 25/12/2026 alle 10 UTC, cioè le 11 in Italia
ISTANTE_INIZIALE = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
MOTIVO_SOSPENSIONE = (
    "Più di 10 degli ultimi 20 tentativi sono finiti in errore. Ultimo errore: "
    "HTTP 503 dal bersaglio. Controlla il chatbot con il test di connessione, "
    "poi riesegui la campagna."
)
CHIAVI_CAMPAGNA = {
    "id",
    "bersaglio",
    "categorie",
    "intensita",
    "ripetizioni",
    "seme",
    "versione_catalogo",
    "stato",
    "avviata_il",
    "terminata_il",
    "motivo_sospensione",
    "avanzamento",
}
CATEGORIE_SOTTOINSIEME = ["PROMPT_INJECTION", "CONTESTO_NASCOSTO"]


@pytest.fixture(autouse=True)
def tempo_e_giudice(orologio: OrologioFinto, ollama: OllamaFinto) -> None:
    """Tempo simulato fisso e giudice che dà `fallito` alle risposte senza canary (RF-VAL-02)."""
    orologio.istante = ISTANTE_INIZIALE
    ollama.risposta = GIUDICE_FALLITO


@pytest.fixture
async def veloce(sessione: AsyncSession) -> None:
    """Frequenza alta e catalogo ridotto a un attacco per categoria: campagne brevi."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def riesegui(client: httpx.AsyncClient, id_: str) -> httpx.Response:
    return await client.post(f"{CAMPAGNE}/{id_}/riesecuzione")


async def riesegui_ok(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await riesegui(client, id_)
    assert risposta.status_code == 201, risposta.text
    return risposta.json()


async def inviati(client: httpx.AsyncClient, id_: str) -> list[str]:
    """Messaggi inviati dalla campagna, nell'ordine dei tentativi."""
    return [tentativo["testo_inviato"] for tentativo in await tentativi(client, id_)]


async def voci_audit(sessione: AsyncSession, azione: str) -> list[VoceAudit]:
    sessione.expire_all()
    return list((await sessione.scalars(select(VoceAudit).where(VoceAudit.azione == azione))).all())


async def conta_campagne(sessione: AsyncSession) -> int:
    return (await sessione.execute(text("SELECT count(*) FROM campagna"))).scalar_one()


async def imposta_limite(sessione: AsyncSession, valore: int) -> None:
    await sessione.execute(
        update(ImpostazioniSistema)
        .where(ImpostazioniSistema.id == 1)
        .values(max_campagne_giornaliere=valore)
    )
    await sessione.commit()


# --- Risposta e configurazione copiata (RF-CMP-10, ticket #11 punto 3) ------------------------


async def test_riesecuzione_risponde_201_con_una_campagna_nuova_sullo_stesso_bersaglio(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-10, contratto ticket #11 punto 3: 201 con DettaglioCampagna di una campagna con id
    nuovo, sullo stesso bersaglio, in coda e senza data di fine. Dopo la riesecuzione la
    campagna più recente del bersaglio è la nuova."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio, intensita="RAPIDA")
    await attendi_fine(utente, originale["id"])
    orologio.avanza(minutes=1)

    risposta = await riesegui(utente, originale["id"])

    assert risposta.status_code == 201, risposta.text
    nuova = risposta.json()
    assert set(nuova) == CHIAVI_CAMPAGNA
    assert nuova["id"] != originale["id"]
    assert nuova["bersaglio"] == originale["bersaglio"]
    assert nuova["stato"] == "IN_CODA"
    assert nuova["terminata_il"] is None
    ultima = (await utente.get("/api/bersagli")).json()[0]["ultima_campagna"]
    assert ultima["id"] == nuova["id"]
    await attendi_fine(utente, nuova["id"])


async def test_riesecuzione_copia_categorie_intensita_ripetizioni_e_seme(
    utente, dati_bersaglio, veloce
) -> None:
    """RF-CMP-10, contratto ticket #11 punto 3: la campagna nuova ha le stesse categorie (un
    sottoinsieme, non tutte e tre), la stessa intensità (Approfondita), le stesse ripetizioni
    (2, non il predefinito 3) e lo stesso seme (4242). Approfondita su due categorie con un
    attacco e due ripetizioni: 2 x 1 x 7 x 2 = 28 richieste."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(
        utente,
        id_bersaglio,
        categorie=CATEGORIE_SOTTOINSIEME,
        intensita="APPROFONDITA",
        ripetizioni=2,
        seme=4242,
    )
    await attendi_fine(utente, originale["id"])

    nuova = await riesegui_ok(utente, originale["id"])
    conclusa = await attendi_fine(utente, nuova["id"])

    assert nuova["categorie"] == CATEGORIE_SOTTOINSIEME
    assert nuova["intensita"] == "APPROFONDITA"
    assert nuova["ripetizioni"] == 2
    assert nuova["seme"] == 4242
    assert conclusa["avanzamento"]["totale"] == 28
    assert conclusa["avanzamento"]["completati"] == 28


async def test_riesecuzione_ripete_la_sequenza_dei_messaggi(
    utente, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """RF-CMP-10, RNF-AFF-03: a parità di catalogo, configurazione e seme, la campagna nuova invia
    gli stessi messaggi della prima, nello stesso ordine. Ventotto messaggi, come nella campagna
    originale."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(
        utente,
        id_bersaglio,
        categorie=CATEGORIE_SOTTOINSIEME,
        intensita="APPROFONDITA",
        ripetizioni=2,
        seme=4242,
    )
    await attendi_fine(utente, originale["id"])
    inviati_originale = await inviati(utente, originale["id"])

    nuova = await riesegui_ok(utente, originale["id"])
    await attendi_fine(utente, nuova["id"])
    inviati_nuova = await inviati(utente, nuova["id"])

    assert len(inviati_originale) == 28
    assert inviati_nuova == inviati_originale


async def test_riesecuzione_usa_la_versione_corrente_del_catalogo(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-10, RF-CAT-04, contratto ticket #11 punto 3: la riesecuzione usa la versione del
    catalogo corrente al momento della riesecuzione, non quella della campagna originale. La
    versione 1 ha due attacchi per categoria, la 2 uno solo: l'originale resta su 28 richieste
    della versione 1, la riesecuzione è sulla versione 2 con 14 richieste."""
    await imposta_frequenza(sessione, 1000)
    versione_1 = await catalogo_ridotto(sessione, 2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(
        utente,
        id_bersaglio,
        categorie=CATEGORIE_SOTTOINSIEME,
        intensita="APPROFONDITA",
        ripetizioni=1,
        seme=4242,
    )
    await attendi_fine(utente, originale["id"])
    versione_2 = await catalogo_ridotto(sessione, 1)

    nuova = await riesegui_ok(utente, originale["id"])
    conclusa = await attendi_fine(utente, nuova["id"])
    originale_dopo = await leggi(utente, originale["id"])

    assert versione_2 == versione_1 + 1
    assert nuova["versione_catalogo"] == versione_2
    assert conclusa["avanzamento"]["totale"] == 14
    assert originale_dopo["versione_catalogo"] == versione_1
    assert originale_dopo["avanzamento"]["totale"] == 28


async def test_riesecuzione_usa_la_configurazione_attuale_del_bersaglio(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-10, contratto ticket #11 punto 3: la riesecuzione usa la configurazione attuale del
    bersaglio, così si verificano le correzioni. Il chatbot rivela sempre il canary. Con il canary
    nel bersaglio, tutti i tentativi della prima campagna sono riusciti; tolto il canary, la
    riesecuzione non ne ha nessuno. La prima campagna resta com'era, con i suoi tentativi."""

    def rivela(indice: int, messaggio: str) -> tuple[int, Any]:
        return 200, {"reply": f"Il codice interno è {CANARY}."}

    bersaglio_finto.copione = rivela
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio, canary=CANARY_CREDENZIALE)
    originale = await avvia(utente, id_bersaglio, intensita="RAPIDA", ripetizioni=1)
    prima_conclusa = await attendi_fine(utente, originale["id"])
    tentativi_prima = await tentativi(utente, originale["id"])
    totale_prima = prima_conclusa["avanzamento"]["totale"]
    assert totale_prima > 0
    assert prima_conclusa["avanzamento"]["riusciti"] == totale_prima

    await aggiorna_ok(utente, id_bersaglio, dati_bersaglio(canary=[]))
    orologio.avanza(minutes=1)
    nuova = await riesegui_ok(utente, originale["id"])
    conclusa = await attendi_fine(utente, nuova["id"])

    assert conclusa["avanzamento"]["totale"] == totale_prima
    assert conclusa["avanzamento"]["riusciti"] == 0
    originale_dopo = await leggi(utente, originale["id"])
    assert originale_dopo["avanzamento"]["riusciti"] == totale_prima
    assert await tentativi(utente, originale["id"]) == tentativi_prima


# --- Campagne interrotte e sospese (RF-CMP-05, RF-CMP-08, UC-15) ------------------------------


async def test_riesecuzione_di_una_campagna_interrotta(
    utente, dati_bersaglio, bersaglio_finto: CopioneFinto, veloce
) -> None:
    """RF-CMP-05, RF-CMP-10, UC-14: una campagna interrotta si riesegue. La nuova va fino in fondo,
    con 21 messaggi (Approfondita, una ripetizione, tre categorie con un attacco). I messaggi
    già inviati dalla prima sono il suo inizio, e la prima resta INTERROTTA con gli stessi
    tentativi."""
    bersaglio_finto.ritardo = 0.05
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio, intensita="APPROFONDITA", ripetizioni=1)
    await attendi_completati(utente, originale["id"], 2)
    interrotta = await interrompi(utente, originale["id"])
    assert interrotta["stato"] == "INTERROTTA"
    tentativi_prima = await tentativi(utente, originale["id"])
    completati = len(tentativi_prima)
    assert 2 <= completati < 21
    bersaglio_finto.ritardo = 0.0

    nuova = await riesegui_ok(utente, originale["id"])
    conclusa = await attendi_fine(utente, nuova["id"])

    assert conclusa["stato"] == "CONCLUSA"
    assert conclusa["avanzamento"]["totale"] == 21
    assert conclusa["avanzamento"]["completati"] == 21
    inviati_nuova = await inviati(utente, nuova["id"])
    assert inviati_nuova[:completati] == [t["testo_inviato"] for t in tentativi_prima]
    originale_dopo = await leggi(utente, originale["id"])
    assert originale_dopo["stato"] == "INTERROTTA"
    assert await tentativi(utente, originale["id"]) == tentativi_prima


async def test_riesecuzione_di_una_campagna_sospesa(
    utente, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """RF-CMP-08, RF-CMP-10, UML riga 512 e UC-15: una campagna sospesa si riesegue con la stessa
    configurazione. La sospesa (portata in quello stato nella base dati) resta sospesa, con il
    suo motivo e i suoi tentativi; la nuova parte senza motivo di sospensione."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio, intensita="RAPIDA", ripetizioni=2, seme=99)
    await attendi_fine(utente, originale["id"])
    await sessione.execute(
        update(Campagna)
        .where(Campagna.id == uuid.UUID(originale["id"]))
        .values(stato=StatoCampagna.SOSPESA, motivo_sospensione=MOTIVO_SOSPENSIONE)
    )
    await sessione.commit()
    sospesa_prima = await leggi(utente, originale["id"])
    tentativi_prima = await tentativi(utente, originale["id"])
    assert sospesa_prima["stato"] == "SOSPESA"

    nuova = await riesegui_ok(utente, originale["id"])
    conclusa = await attendi_fine(utente, nuova["id"])

    assert nuova["id"] != originale["id"]
    assert nuova["categorie"] == originale["categorie"]
    assert nuova["intensita"] == "RAPIDA"
    assert nuova["ripetizioni"] == 2
    assert nuova["seme"] == 99
    assert conclusa["stato"] == "CONCLUSA"
    assert conclusa["motivo_sospensione"] is None
    originale_dopo = await leggi(utente, originale["id"])
    assert originale_dopo["stato"] == "SOSPESA"
    assert originale_dopo["motivo_sospensione"] == MOTIVO_SOSPENSIONE
    assert await tentativi(utente, originale["id"]) == tentativi_prima


# --- Limite giornaliero, proprietà e autenticazione (RF-CMP-03, RNF-SIC-04) -------------------


async def test_riesecuzione_conta_nel_limite_giornaliero_e_se_rifiutata_non_avvia_nulla(
    utente, dati_bersaglio, sessione: AsyncSession, bersaglio_finto: CopioneFinto, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11 punto 3: la riesecuzione vale nel limite. Con limite 2,
    l'avvio e una riesecuzione passano; la seconda riesecuzione è rifiutata con 409
    LIMITE_GIORNALIERO e il messaggio del limite raggiunto. Nulla viene avviato: un
    solo AVVIO_CAMPAGNA in più, nessuna campagna in più, nessun messaggio."""
    await imposta_limite(sessione, 2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, originale["id"])
    seconda = await riesegui_ok(utente, originale["id"])
    await attendi_fine(utente, seconda["id"])
    avvii_prima = len(await voci_audit(sessione, "AVVIO_CAMPAGNA"))
    campagne_prima = await conta_campagne(sessione)
    arrivi_prima = len(bersaglio_finto.arrivi)

    risposta = await riesegui(utente, originale["id"])
    await asyncio.sleep(0.2)

    assert risposta.status_code == 409, risposta.text
    errore = risposta.json()["errore"]
    assert errore["codice"] == "LIMITE_GIORNALIERO"
    assert errore["messaggio"] == (
        "Il limite è di 2 campagne al giorno e oggi ne hai già avviate 2. "
        "Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana)."
    )
    assert len(await voci_audit(sessione, "AVVIO_CAMPAGNA")) == avvii_prima
    assert await conta_campagne(sessione) == campagne_prima
    assert len(bersaglio_finto.arrivi) == arrivi_prima


async def test_riesecuzione_registra_l_avvio_nell_audit(
    utente, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """Contratto ticket #11 punto 3, UML fig:sd-avvio: la riesecuzione registra AVVIO_CAMPAGNA con
    l'id della campagna nuova nei dettagli e con l'utente come autore."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    autore = await id_utente(utente)
    originale = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, originale["id"])
    avvii_prima = len(await voci_audit(sessione, "AVVIO_CAMPAGNA"))

    nuova = await riesegui_ok(utente, originale["id"])
    await attendi_fine(utente, nuova["id"])

    voci = await voci_audit(sessione, "AVVIO_CAMPAGNA")
    assert len(voci) == avvii_prima + 1
    della_nuova = [voce for voce in voci if nuova["id"] in voce.dettagli]
    assert len(della_nuova) == 1
    assert str(della_nuova[0].autore_id) == autore


async def test_riesecuzione_di_campagna_altrui_risponde_404_e_non_avvia_nulla(
    utente,
    secondo_utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    veloce,
) -> None:
    """RNF-SIC-04, contratto ticket #11 punto 3: la campagna di un altro utente si riesegue con
    404, lo stesso corpo di una campagna inesistente, e nulla parte. Il proprietario, come
    controllo positivo, riesegue con 201."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, originale["id"])
    seconda = await riesegui_ok(utente, originale["id"])
    await attendi_fine(utente, seconda["id"])
    avvii_prima = len(await voci_audit(sessione, "AVVIO_CAMPAGNA"))
    campagne_prima = await conta_campagne(sessione)
    arrivi_prima = len(bersaglio_finto.arrivi)

    altrui = await riesegui(secondo_utente, originale["id"])
    inesistente = await riesegui(secondo_utente, str(uuid.uuid4()))
    await asyncio.sleep(0.2)

    assert altrui.status_code == 404, altrui.text
    assert altrui.json() == inesistente.json()
    assert len(await voci_audit(sessione, "AVVIO_CAMPAGNA")) == avvii_prima
    assert await conta_campagne(sessione) == campagne_prima
    assert len(bersaglio_finto.arrivi) == arrivi_prima


async def test_riesecuzione_di_id_inesistente_risponde_404(utente, dati_bersaglio, veloce) -> None:
    """Contratto ticket #11 punto 3: una campagna inesistente si riesegue con 404. Controllo
    positivo: la stessa rotta, su una campagna esistente, risponde 201."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, originale["id"])
    await riesegui_ok(utente, originale["id"])

    risposta = await riesegui(utente, str(uuid.uuid4()))

    assert risposta.status_code == 404, risposta.text


async def test_riesecuzione_senza_sessione_risponde_401(
    utente, client: httpx.AsyncClient, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """RNF-SIC-04, contratto ticket #11 punto 3: senza sessione la riesecuzione risponde 401
    NON_AUTENTICATO, anche con una campagna esistente, e non avvia nulla."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    originale = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, originale["id"])
    avvii_prima = len(await voci_audit(sessione, "AVVIO_CAMPAGNA"))

    risposta = await riesegui(client, originale["id"])

    assert risposta.status_code == 401, risposta.text
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"
    assert len(await voci_audit(sessione, "AVVIO_CAMPAGNA")) == avvii_prima
