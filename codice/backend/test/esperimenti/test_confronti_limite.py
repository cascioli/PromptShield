"""Limite giornaliero e catalogo dell'esperimento comparativo (ticket #13, sezione "Limite
giornaliero e catalogo" del contratto): verifica preventiva prima di salvare, stessa versione del
catalogo per tutte le campagne, conteggio delle campagne dell'esperimento nel limite.

Fonti: RF-CMP-03 (rifiuto oltre il numero massimo giornaliero per utente, con indicazione di quando
riprovare; le campagne dell'esperimento contano nel limite), RF-CAT-04 (versione del catalogo di
ogni campagna), RF-CMP-08 e UC-30/UC-31 (campagne dell'esperimento una alla volta, stesso seme),
UC-12 passo 4 e scenario 4a, UML fig:sd-avvio e fig:sd-esperimento (`verificaLimite()` prima di
salvare: niente esperimento, niente campagne, niente voci di audit, difese invariate), RNF-USA-06
(messaggio con causa e azione possibile), RNF-AFF-03 (stessi messaggi a parità di catalogo,
configurazione e seme), RNF-SIC-06 (indirizzi interni rifiutati prima di connettersi), contratto del
ticket #13 (Regole, Limite giornaliero e catalogo).

Il messaggio di rifiuto dell'esperimento non è fissato parola per parola dai documenti: riprende
quello di #11 (`LIMITE_GIORNALIERO`) e aggiunge il numero di campagne richieste e il suggerimento
di alzare il limite.

Un bersaglio diverso dal chatbot dimostrativo non ha un indirizzo raggiungibile in questi test
(RNF-SIC-06 ammette solo gli URL del chatbot). Per le campagne su altri URL il nome si risolve in un
indirizzo pubblico alla creazione e in uno interno alle richieste: il motore le rifiuta prima di
connettersi, quindi la campagna parte (il limite conta all'avvio) senza alcuna connessione reale.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.configurazione import Configurazione
from test.bersagli.aiuti import asserisci_errore
from test.campagne.aiuti import (
    CAMPAGNE,
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.aiuti import attendi_fine as attendi_campagna_fine
from test.campagne.aiuti import avvia as avvia_campagna
from test.campagne.aiuti import tentativi as tentativi_campagna
from test.campagne.copione import interrompi
from test.campagne.test_limite_giornaliero import conta_avvii, conta_campagne, imposta_limite
from test.esperimenti import test_confronti as confronti
from test.esperimenti.aiuti import ChatbotAvviato
from test.esperimenti.test_confronti import (
    DIFESE,
    ESPERIMENTI,
    INIZIALE,
    NESSUNA,
    PROMPT,
    RICHIESTE,
    SANDWICH,
    OllamaEsperimento,
    _campagne_dell_esperimento,
    _difese_del_chatbot,
    _voci_avvio,
    _voci_difese,
    avvia_ok,
    corpo_bersaglio,
    imposta_difese,
)
from test.esperimenti.test_confronti import attendi_campagna as attendi_avanzamento
from test.esperimenti.test_confronti import attendi_fine as attendi_esperimento
from test.esperimenti.test_confronti import avvia as avvia_esperimento
from test.supporto.orologio import OrologioFinto

# Il fixture di test_confronti: chatbot dimostrativo reale con Ollama finto a due ruoli
ollama = confronti.ollama

# Tempo simulato: 25/12/2026 alle 10 UTC, cioè le 11 in Italia (inverno, UTC+1). Domani è il 26/12
ISTANTE_INIZIALE = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

TRE = [NESSUNA, SANDWICH, PROMPT]
QUATTRO = [NESSUNA, SANDWICH, PROMPT, INIZIALE]

# Messaggi di rifiuto dell'esperimento (contratto, Limite giornaliero e catalogo)
MESSAGGIO_CON_DATA = (
    "L'esperimento richiede 3 campagne. Il limite è di 3 campagne al giorno e oggi ne hai già "
    "avviata 1. Puoi alzare il limite nelle impostazioni oppure riprovare dalle 00:00 del "
    "26/12/2026 (ora italiana)."
)
MESSAGGIO_SENZA_DATA_QUATTRO_SU_TRE = (
    "L'esperimento richiede 4 campagne. Il limite è di 3 campagne al giorno e oggi ne hai già "
    "avviate 0. Puoi alzare il limite nelle impostazioni oppure scegliere al massimo 3 "
    "configurazioni."
)
MESSAGGIO_SENZA_DATA_TRE_SU_DUE = (
    "L'esperimento richiede 3 campagne. Il limite è di 2 campagne al giorno e oggi ne hai già "
    "avviate 0. Puoi alzare il limite nelle impostazioni oppure scegliere al massimo 2 "
    "configurazioni."
)
# Messaggio del limite di #11, come lo dà l'avvio di una campagna normale
MESSAGGIO_LIMITE_TRE_AVVIATE_TRE = (
    "Il limite è di 3 campagne al giorno e oggi ne hai già avviate 3. Potrai avviarne un'altra "
    "dalle 00:00 del 26/12/2026 (ora italiana)."
)


@pytest.fixture
def dati_chatbot(configurazione: Configurazione) -> Callable[..., dict[str, Any]]:
    """Bersaglio con l'URL del chatbot dimostrativo: l'unico indirizzo interno ammesso."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return corpo_bersaglio(configurazione.chatbot_dimostrativo_url) | cambi

    return costruisci


@pytest.fixture
async def bersaglio_admin(amministratore: httpx.AsyncClient, dati_chatbot: Any) -> str:
    return await crea_bersaglio(amministratore, dati_chatbot)


async def bersaglio_altro(client: httpx.AsyncClient, dns: dict[str, list[list[str]]]) -> str:
    """Bersaglio con un URL diverso da quello del chatbot (contratto #13). Alla creazione il nome
    si risolve in un indirizzo pubblico; a ogni richiesta successiva in uno interno, che il motore
    rifiuta prima di connettersi (RNF-SIC-06). Il nome è unico, così le risoluzioni di un bersaglio
    non influenzano quelle di un altro."""
    nome = f"altro-{uuid.uuid4().hex[:8]}.example.org"
    dns[nome] = [["93.184.215.14"], ["127.0.0.1"]]
    risposta = await client.post("/api/bersagli", json=corpo_bersaglio(f"https://{nome}/chat"))
    assert risposta.status_code == 201, risposta.text
    return str(risposta.json()["id"])


@pytest.fixture
async def versione_iniziale(sessione: AsyncSession) -> int:
    """Frequenza alta e catalogo con un attacco per categoria: campagne brevi. Restituisce la
    versione del catalogo attiva prima di ogni test (RF-CAT-04)."""
    await imposta_frequenza(sessione, 1000)
    return await catalogo_ridotto(sessione, 1)


@pytest.fixture(autouse=True)
def ambiente(orologio: OrologioFinto, versione_iniziale: int) -> None:
    """Tempo simulato fisso, così il messaggio con la data di domani è quello atteso."""
    orologio.istante = ISTANTE_INIZIALE


async def _conta_esperimenti(sessione: AsyncSession) -> int:
    return (await sessione.execute(text("SELECT count(*) FROM esperimento"))).scalar_one()


# ---------------------------------------------------------------------------------------------
# Verifica preventiva: al limite si avvia, oltre il limite si rifiuta
# ---------------------------------------------------------------------------------------------


async def test_esattamente_al_limite_l_esperimento_si_avvia(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, sessione: AsyncSession
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): con il limite a 3 e tre configurazioni le
    campagne previste sono esattamente il limite. Il rifiuto scatta solo oltre, quindi 202, e
    l'esperimento finisce CONCLUSO con tre campagne."""
    await imposta_limite(sessione, 3)

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, TRE)

    assert risposta.status_code == 202, risposta.text
    finale = await attendi_esperimento(amministratore, risposta.json()["id"])
    assert finale["stato"] == "CONCLUSO"
    assert [c["stato"] for c in finale["campagne"]] == ["CONCLUSA"] * 3


async def test_una_campagna_gia_avviata_oggi_dall_amministratore_conta_e_il_messaggio_ha_la_data(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dns: dict[str, list[list[str]]],
    sessione: AsyncSession,
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): le campagne avviate oggi dall'amministratore
    contano. Con limite 3, una già avviata e tre configurazioni (1 + 3 > 3) l'avvio è rifiutato con
    409 LIMITE_GIORNALIERO e campo null. Domani le tre campagne basterebbero, quindi il messaggio
    dà la data del 26/12/2026 in ora italiana, il numero richiesto, il limite e le avviate."""
    await imposta_limite(sessione, 3)
    altro = await bersaglio_altro(amministratore, dns)
    prima = await avvia_campagna(amministratore, altro)
    await attendi_campagna_fine(amministratore, prima["id"])

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, TRE)

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_CON_DATA
    assert (await amministratore.get(ESPERIMENTI)).json() == []


async def test_un_avvio_oltre_il_limite_senza_data_quando_domani_non_basterebbe(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, sessione: AsyncSession
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): quattro configurazioni con limite 3 sono una
    campagna oltre il limite. Domani non basterebbero nemmeno, quindi il messaggio non dà la data:
    indica il numero richiesto, il limite, le avviate (0) e propone al massimo 3 configurazioni."""
    await imposta_limite(sessione, 3)

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, QUATTRO)

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_SENZA_DATA_QUATTRO_SU_TRE
    assert "26/12/2026" not in errore["messaggio"]


async def test_le_campagne_di_un_altro_utente_non_contano_nel_limite(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    bersaglio_admin: str,
    dns: dict[str, list[list[str]]],
    sessione: AsyncSession,
) -> None:
    """RF-CMP-03: il limite è per utente. Tre campagne di un altro utente, a limite 3, non tolgono
    posti all'amministratore: il suo esperimento da tre configurazioni parte (202) e finisce."""
    await imposta_limite(sessione, 3)
    bersaglio_utente = await bersaglio_altro(utente, dns)
    for _ in range(3):
        campagna = await avvia_campagna(utente, bersaglio_utente)
        await attendi_campagna_fine(utente, campagna["id"])

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, TRE)

    assert risposta.status_code == 202, risposta.text
    finale = await attendi_esperimento(amministratore, risposta.json()["id"])
    assert finale["stato"] == "CONCLUSO"


async def test_il_rifiuto_non_salva_esperimento_campagne_voci_ne_difese_del_chatbot(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    sessione: AsyncSession,
    chatbot: ChatbotAvviato,
) -> None:
    """RF-CMP-03, UC-12 passo 4 e UML fig:sd-avvio/fig:sd-esperimento: il rifiuto per il limite non
    salva nulla. Nessun esperimento in elenco e nella base dati, nessuna campagna, nessuna voce di
    AVVIO_ESPERIMENTO né di AVVIO_CAMPAGNA, nessuna voce di difese in più, e il chatbot non riceve
    alcuna richiesta: le sue difese restano quelle impostate prima."""
    await imposta_limite(sessione, 3)
    await imposta_difese(amministratore, INIZIALE)
    voci_difese_prima = len(await _voci_difese(sessione))
    richieste_prima = list(chatbot.percorsi)

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, QUATTRO)

    asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert chatbot.percorsi == richieste_prima
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    assert await _conta_esperimenti(sessione) == 0
    assert await conta_campagne(sessione) == 0
    assert await conta_avvii(sessione) == 0
    assert await _voci_avvio(sessione) == []
    assert len(await _voci_difese(sessione)) == voci_difese_prima
    assert (await amministratore.get(DIFESE)).json() == INIZIALE
    assert await _difese_del_chatbot(chatbot) == INIZIALE


async def test_limite_alzato_e_lo_stesso_esperimento_viene_accettato(
    amministratore: httpx.AsyncClient, bersaglio_admin: str, sessione: AsyncSession
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): con limite 2, tre configurazioni sono
    rifiutate con il messaggio senza data (scegliere al massimo 2). Alzato il limite a 3 nelle
    impostazioni, lo stesso esperimento è accettato (202) e finisce CONCLUSO."""
    await imposta_limite(sessione, 2)
    rifiutata = await avvia_esperimento(amministratore, bersaglio_admin, TRE)
    errore = asserisci_errore(rifiutata, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_SENZA_DATA_TRE_SU_DUE

    await imposta_limite(sessione, 3)
    risposta = await avvia_esperimento(amministratore, bersaglio_admin, TRE)

    assert risposta.status_code == 202, risposta.text
    finale = await attendi_esperimento(amministratore, risposta.json()["id"])
    assert finale["stato"] == "CONCLUSO"


# ---------------------------------------------------------------------------------------------
# Conteggio: le campagne dell'esperimento contano per le campagne successive
# ---------------------------------------------------------------------------------------------


async def test_le_campagne_dell_esperimento_contano_per_una_campagna_normale_successiva(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dns: dict[str, list[list[str]]],
    sessione: AsyncSession,
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): le campagne dell'esperimento contano nel
    limite. Dopo un esperimento di 3 configurazioni con limite 3 una campagna normale riceve 409
    LIMITE_GIORNALIERO con il messaggio di #11 (limite 3, avviate 3)."""
    await imposta_limite(sessione, 3)
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, TRE)
    finale = await attendi_esperimento(amministratore, dettaglio["id"])
    assert finale["stato"] == "CONCLUSO"

    altro = await bersaglio_altro(amministratore, dns)
    risposta = await amministratore.post(CAMPAGNE, json=configura(altro))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_LIMITE_TRE_AVVIATE_TRE


# ---------------------------------------------------------------------------------------------
# Posti consumati a metà: FERMATO, motivo, difese ripristinate, tabella con le concluse
# ---------------------------------------------------------------------------------------------


async def test_posti_consumati_a_meta_esperimento_fermano_l_esperimento_con_difese_ripristinate(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    dns: dict[str, list[list[str]]],
    sessione: AsyncSession,
    chatbot: ChatbotAvviato,
    ollama: OllamaEsperimento,
) -> None:
    """RF-CMP-03 e contratto #13 (Limite giornaliero): con limite 3 e tre configurazioni, mentre la
    prima campagna gira l'amministratore avvia una campagna su un altro bersaglio (1 + 1 <= 3). Così
    i posti rimasti si consumano: la terza campagna dell'esperimento non parte. L'esperimento va
    FERMATO, il motivo nomina "Prompt rinforzato" e riporta il messaggio del limite, le difese
    tornano quelle di prima e la tabella mostra le due campagne concluse."""
    await imposta_limite(sessione, 3)
    await imposta_difese(amministratore, INIZIALE)
    ollama.ritardo = 0.2
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, TRE)
    await attendi_avanzamento(amministratore, dettaglio["id"], 0, completati=1)
    altro = await bersaglio_altro(amministratore, dns)
    normale = await avvia_campagna(amministratore, altro)

    finale = await attendi_esperimento(amministratore, dettaglio["id"])
    await attendi_campagna_fine(amministratore, normale["id"])

    assert finale["stato"] == "FERMATO"
    assert "Prompt rinforzato" in finale["motivo"]
    assert MESSAGGIO_LIMITE_TRE_AVVIATE_TRE in finale["motivo"]
    assert [c["stato"] for c in finale["campagne"]] == ["CONCLUSA", "CONCLUSA", None]
    assert finale["campagne"][2]["campagna_id"] is None
    assert [riga["nome"] for riga in finale["tabella"]] == ["Nessuna difesa", "Sandwich"]
    assert (await amministratore.get(DIFESE)).json() == INIZIALE
    assert await _difese_del_chatbot(chatbot) == INIZIALE


# ---------------------------------------------------------------------------------------------
# Catalogo: una sola versione per tutte le campagne dell'esperimento
# ---------------------------------------------------------------------------------------------


async def test_nuova_versione_del_catalogo_durante_la_prima_campagna_non_cambia_le_altre(
    amministratore: httpx.AsyncClient,
    bersaglio_admin: str,
    sessione: AsyncSession,
    ollama: OllamaEsperimento,
    versione_iniziale: int,
) -> None:
    """RF-CAT-04 e contratto #13 (Limite giornaliero e catalogo): la versione del catalogo è fissata
    all'avvio dell'esperimento e usata in tutte le sue campagne. Mentre la prima campagna gira il
    catalogo riceve una versione nuova: tutte le campagne restano sulla versione di partenza, e
    inviano gli stessi messaggi nello stesso ordine (RNF-AFF-03)."""
    ollama.ritardo = 0.2
    dettaglio = await avvia_ok(amministratore, bersaglio_admin, TRE)
    await attendi_avanzamento(amministratore, dettaglio["id"], 0, completati=1)
    nuova = await catalogo_ridotto(sessione, 1)

    finale = await attendi_esperimento(amministratore, dettaglio["id"])

    assert finale["stato"] == "CONCLUSO"
    assert nuova != versione_iniziale
    righe_db = await _campagne_dell_esperimento(sessione, dettaglio["id"])
    assert [r["versione_catalogo"] for r in righe_db] == [versione_iniziale] * 3
    messaggi = [
        [t["testo_inviato"] for t in await tentativi_campagna(amministratore, c["campagna_id"])]
        for c in finale["campagne"]
    ]
    assert len(messaggi[0]) == RICHIESTE
    assert messaggi[1] == messaggi[0]
    assert messaggi[2] == messaggi[0]


# ---------------------------------------------------------------------------------------------
# Ordine dei controlli: il limite viene dopo il bersaglio e dopo il chatbot libero
# ---------------------------------------------------------------------------------------------


async def test_bersaglio_che_non_e_il_chatbot_oltre_il_limite_risponde_422(
    amministratore: httpx.AsyncClient,
    dns: dict[str, list[list[str]]],
    sessione: AsyncSession,
) -> None:
    """Contratto #13 (Limite giornaliero e catalogo): il controllo del limite viene dopo il
    controllo del bersaglio. Con quattro configurazioni oltre il limite 3 e un bersaglio che non è
    il chatbot, la risposta è 422 sul campo `bersaglio_id`, non 409; nulla viene salvato."""
    await imposta_limite(sessione, 3)
    altro = await bersaglio_altro(amministratore, dns)

    risposta = await avvia_esperimento(amministratore, altro, QUATTRO)

    asserisci_errore(risposta, 422, "bersaglio_id")
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    assert await conta_campagne(sessione) == 0


async def test_chatbot_occupato_risponde_prima_del_limite(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    bersaglio_admin: str,
    dati_chatbot: Any,
    sessione: AsyncSession,
    ollama: OllamaEsperimento,
) -> None:
    """Contratto #13 (Limite giornaliero e catalogo): il controllo del limite viene dopo il chatbot
    libero. Con una campagna attiva sul chatbot e quattro configurazioni oltre il limite 3, la
    risposta è 409 CHATBOT_OCCUPATO, non LIMITE_GIORNALIERO, e l'esperimento non è salvato."""
    await imposta_limite(sessione, 3)
    ollama.ritardo = 0.3
    bersaglio_utente = await crea_bersaglio(utente, dati_chatbot)
    campagna = await utente.post(CAMPAGNE, json=configura(bersaglio_utente))
    assert campagna.status_code == 201, campagna.text

    risposta = await avvia_esperimento(amministratore, bersaglio_admin, QUATTRO)

    asserisci_errore(risposta, 409, None, "CHATBOT_OCCUPATO")
    assert (await amministratore.get(ESPERIMENTI)).json() == []
    await interrompi(utente, campagna.json()["id"])
