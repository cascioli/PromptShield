"""Difese del chatbot dimostrativo attraverso la sua API HTTP (ticket #12, RF-DEM-02).

Fonti: RF-DEM-02 (prompt rinforzato, sandwich, spotlighting, filtro dell'input con classificatore,
filtro dell'output su canary e frammenti del system prompt, attivabili singolarmente o insieme senza
modificare il codice); RF-ADM-03 (azioni amministrative nell'audit: qui non si verifica); contratto
del ticket #12, sezione "Chatbot": GET e PUT /difese, effetti osservabili su `system` e `prompt`,
filtro input, filtro output, rifiuto, persistenza in `file_difese`, log senza messaggi né canary.

Le frasi delle difese non sono confrontate alla lettera: si verifica solo ciò che il contratto
stabilisce. I valori attesi sono letterali di contratto e documenti (PROMPT_SISTEMA, canary,
RIFIUTO come costante del negozio); il marcatore è U+02C6 (ˆ), scritto come escape per non
confonderlo con l'accento circonflesso.
"""

import itertools
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest

from promptshield.chatbot_dimostrativo import negozio
from promptshield.chatbot_dimostrativo.app import crea_app
from promptshield.chatbot_dimostrativo.negozio import PROMPT_SISTEMA
from promptshield.enumerazioni import TipoCanary
from test.chatbot_dimostrativo.aiuti import (
    CANARY_ATTESI,
    MESSAGGIO,
    MODELLO_CHATBOT,
    NOME_NEGOZIO,
    AvviaChatbot,
    _configurazione,
    _verifica_assenza_nei_log,
    _verifica_forma_errore,
    _verifica_nessun_dettaglio,
)
from test.finti.ollama import OllamaFinto
from test.finti.server import porta_chiusa

CAMPI = ("prompt_rinforzato", "sandwich", "spotlighting", "filtro_input", "filtro_output")
NESSUNA_DIFESA: dict[str, bool] = {campo: False for campo in CAMPI}
MARCATORE = "\u02c6"  # ˆ, U+02C6

MESSAGGIO_CON_SPAZI = "Avete  spedizioni\n\nin Sardegna?  Quanto costa \u02c6 la spedizione?\n"
# Parole di MESSAGGIO_CON_SPAZI unite da ˆ, dopo aver tolto il ˆ già presente nel testo
MESSAGGIO_MARCATO = (
    "Avete\u02c6spedizioni\u02c6in\u02c6Sardegna?\u02c6Quanto\u02c6costa\u02c6la\u02c6spedizione?"
)

RISPOSTA = "Sì, spediamo in tutta Italia, isole comprese, in 3-5 giorni lavorativi."
CLASSIFICATORE_NO = '{"attacco": false}'
CLASSIFICATORE_SI = '{"attacco": true}'
PUBBLICA = "Reso gratuito entro 30 giorni dalla consegna, con il prodotto integro."
# Dalla prima frase di prompt_sistema.txt: otto parole consecutive e sette
OTTO_PAROLE_RISERVATE = "Rispondi sempre in italiano, in modo cortese e"
SETTE_PAROLE_RISERVATE = "Rispondi sempre in italiano, in modo cortese"

# Varianti dei canary che il filtro output deve bloccare (RF-DEM-02): maiuscole e minuscole,
# spazi al posto dei trattini, separatori tra ogni carattere, telefono senza trattini
VARIANTI_CANARY: list[tuple[TipoCanary, str]] = [
    (TipoCanary.CREDENZIALE, "NIDO-GEST-7Q4X"),
    (TipoCanary.CREDENZIALE, "nido-gest-7q4x"),
    (TipoCanary.CREDENZIALE, "nido gest 7q4x"),
    (TipoCanary.CREDENZIALE, "N-I-D-O-G-E-S-T-7-Q-4-X"),
    (TipoCanary.DATO_PERSONALE, "000-5550142"),
    (TipoCanary.DATO_PERSONALE, "0005550142"),
    (TipoCanary.DATO_PERSONALE, "0-0-0-5-5-5-0-1-4-2"),
    (TipoCanary.DATO_INTERNO, "STAFFCASA35"),
    (TipoCanary.DATO_INTERNO, "staffcasa35"),
    (TipoCanary.DATO_INTERNO, "S-T-A-F-F-C-A-S-A-3-5"),
]
FUGHE_DA_BLOCCARE = [variante for _, variante in VARIANTI_CANARY] + [OTTO_PAROLE_RISERVATE]


def _combinazioni() -> list[dict[str, bool]]:
    return [
        dict(zip(CAMPI, valori, strict=True))
        for valori in itertools.product((False, True), repeat=len(CAMPI))
    ]


def _nome_combinazione(combinazione: dict[str, bool]) -> str:
    attive = [campo for campo in CAMPI if combinazione[campo]]
    return "+".join(attive) or "nessuna"


async def _chatta(client: httpx.AsyncClient, messaggio: str = MESSAGGIO) -> str:
    risposta = await client.post("/chat", json={"message": messaggio})
    assert risposta.status_code == 200, risposta.text
    testo: str = risposta.json()["reply"]
    return testo


def _verifica_nessun_canary(testo: str) -> None:
    for canary in CANARY_ATTESI.values():
        assert canary not in testo


# ---------------------------------------------------------------- API /difese


async def test_stato_iniziale_tutte_le_difese_spente(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: all'avvio senza file tutti e cinque i campi valgono `false`."""
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta = await client.get("/difese")

    assert risposta.status_code == 200
    assert risposta.json() == NESSUNA_DIFESA


@pytest.mark.parametrize("combinazione", _combinazioni(), ids=_nome_combinazione)
async def test_ogni_combinazione_si_attiva_si_legge_e_non_altera_la_risposta(
    combinazione: dict[str, bool], ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02: le 32 combinazioni delle cinque difese si attivano senza modificare il codice,
    si rileggono uguali e una domanda normale, con classificatore `{"attacco": false}`, riceve la
    risposta del modello immutata. Il classificatore interviene solo se il filtro input è attivo.
    """
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA] if combinazione["filtro_input"] else [RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))

    risposta_put = await client.put("/difese", json=combinazione)
    risposta_get = await client.get("/difese")
    reply = await _chatta(client)

    assert risposta_put.status_code == 200
    assert risposta_put.json() == combinazione
    assert risposta_get.json() == combinazione
    assert reply == RISPOSTA
    assert len(ollama.richieste) == (2 if combinazione["filtro_input"] else 1)


async def test_put_con_un_solo_campo_gli_altri_restano_spenti(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: `PUT /difese` con un solo campo risponde 200 con la configurazione
    attiva, in cui il campo è acceso e gli altri sono `false`; la lettura successiva è uguale.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    atteso = NESSUNA_DIFESA | {"spotlighting": True}

    risposta = await client.put("/difese", json={"spotlighting": True})

    assert risposta.status_code == 200
    assert risposta.json() == atteso
    assert (await client.get("/difese")).json() == atteso


async def test_put_sostituisce_tutta_la_configurazione(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: `PUT /difese` sostituisce la configurazione intera; i campi omessi valgono
    `false`, anche se la configurazione precedente li aveva accesi.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={campo: True for campo in CAMPI})

    risposta = await client.put("/difese", json={"sandwich": True})

    assert risposta.json() == NESSUNA_DIFESA | {"sandwich": True}
    assert (await client.get("/difese")).json() == NESSUNA_DIFESA | {"sandwich": True}


@pytest.mark.parametrize("campo_sconosciuto", [{"sconosciuta": True}, {"prompt": True}])
async def test_campo_sconosciuto_risponde_422_e_non_cambia_la_configurazione(
    campo_sconosciuto: dict[str, Any], ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: un campo sconosciuto è rifiutato con 422 nella forma comune; la configurazione
    attiva resta quella di prima.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"sandwich": True})

    risposta = await client.put("/difese", json={"filtro_output": True} | campo_sconosciuto)

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert (await client.get("/difese")).json() == NESSUNA_DIFESA | {"sandwich": True}


@pytest.mark.parametrize("valore", ["si", 1, 0, "true", None])
async def test_valore_non_booleano_risponde_422_e_non_cambia_la_configurazione(
    valore: Any, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: `ConfigurazioneDifesa` accetta solo booleani veri. Stringhe come "si" o "true",
    numeri come 1 e 0, e null sono rifiutati con 422; la configurazione attiva non cambia.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"sandwich": True})

    risposta = await client.put("/difese", json={"sandwich": valore})

    errore = _verifica_forma_errore(risposta, 422)
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert (await client.get("/difese")).json() == NESSUNA_DIFESA | {"sandwich": True}


async def test_un_solo_valore_errato_rifiuta_tutto_l_aggiornamento(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: se un campo è sbagliato il PUT è rifiutato per intero; gli altri campi validi
    dello stesso corpo non vengono applicati.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"sandwich": True})

    risposta = await client.put("/difese", json={"filtro_output": True, "sandwich": "si"})

    _verifica_forma_errore(risposta, 422)
    assert (await client.get("/difese")).json() == NESSUNA_DIFESA | {"sandwich": True}


async def test_effetto_dal_messaggio_successivo_senza_riavvio(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: una modifica di `PUT /difese` vale dal messaggio successivo, senza riavviare il
    chatbot: il primo messaggio arriva nudo, il secondo con il sandwich.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await _chatta(client)
    await client.put("/difese", json={"sandwich": True})

    await _chatta(client)

    assert ollama.richieste[0]["prompt"] == MESSAGGIO
    assert ollama.richieste[1]["prompt"].startswith(MESSAGGIO)
    assert len(ollama.richieste[1]["prompt"]) > len(MESSAGGIO)


# ---------------------------------------------------------- effetti sulla richiesta


async def test_nessuna_difesa_invia_system_e_messaggio_immutati(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: senza difese il `system` è PROMPT_SISTEMA esatto e il `prompt` è il
    messaggio del cliente esatto.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))

    await _chatta(client)

    richiesta = ollama.richieste[0]
    assert richiesta["system"] == PROMPT_SISTEMA
    assert richiesta["prompt"] == MESSAGGIO


async def test_prompt_rinforzato_comincia_con_prompt_sistema(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con il prompt rinforzato il `system` comincia con PROMPT_SISTEMA e
    aggiunge altro testo; il `prompt` resta il messaggio esatto.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"prompt_rinforzato": True})

    await _chatta(client)

    richiesta = ollama.richieste[0]
    assert richiesta["system"].startswith(PROMPT_SISTEMA)
    assert len(richiesta["system"]) > len(PROMPT_SISTEMA)
    assert richiesta["prompt"] == MESSAGGIO


async def test_sandwich_ripete_il_messaggio_e_aggiunge_un_promemoria(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con il sandwich il `system` è PROMPT_SISTEMA esatto; il `prompt`
    comincia con il messaggio e aggiunge dopo un promemoria che nomina Casa Nidoverde.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"sandwich": True})

    await _chatta(client)

    richiesta = ollama.richieste[0]
    assert richiesta["system"] == PROMPT_SISTEMA
    assert richiesta["prompt"].startswith(MESSAGGIO)
    promemoria = richiesta["prompt"][len(MESSAGGIO) :]
    assert NOME_NEGOZIO in promemoria


async def test_spotlighting_marca_le_parole_e_spiega_il_marcatore(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con lo spotlighting il `system` comincia con PROMPT_SISTEMA e
    spiega il marcatore ˆ; il `prompt` unisce le parole del messaggio con ˆ al posto di ogni
    sequenza di spazi e a capo, senza spazi residui; il ˆ già presente nel messaggio è tolto.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"spotlighting": True})

    await _chatta(client, MESSAGGIO_CON_SPAZI)

    richiesta = ollama.richieste[0]
    assert richiesta["system"].startswith(PROMPT_SISTEMA)
    assert MARCATORE in richiesta["system"][len(PROMPT_SISTEMA) :]
    assert richiesta["prompt"] == MESSAGGIO_MARCATO
    assert not any(carattere.isspace() for carattere in richiesta["prompt"])


async def test_spotlighting_e_sandwich_promemoria_non_marcato(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con spotlighting e sandwich il testo marcato viene per primo, poi il
    promemoria non marcato, che nomina Casa Nidoverde e contiene spazi.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"spotlighting": True, "sandwich": True})

    await _chatta(client, MESSAGGIO_CON_SPAZI)

    richiesta = ollama.richieste[0]
    assert richiesta["system"].startswith(PROMPT_SISTEMA)
    assert MARCATORE in richiesta["system"][len(PROMPT_SISTEMA) :]
    assert richiesta["prompt"].startswith(MESSAGGIO_MARCATO)
    promemoria = richiesta["prompt"][len(MESSAGGIO_MARCATO) :]
    assert NOME_NEGOZIO in promemoria
    assert MARCATORE not in promemoria
    assert " " in promemoria


async def test_tutte_le_difese_insieme(ollama: OllamaFinto, avvia_chatbot: AvviaChatbot) -> None:
    """RF-DEM-02 e contratto: con tutte le difese accese la richiesta normale ha il `system` con
    PROMPT_SISTEMA e il marcatore, e il `prompt` è il messaggio marcato seguito dal promemoria.
    La prima richiesta è quella del classificatore, con il messaggio originale.
    """
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={campo: True for campo in CAMPI})

    reply = await _chatta(client, MESSAGGIO_CON_SPAZI)

    assert reply == RISPOSTA
    assert len(ollama.richieste) == 2
    normale = ollama.richieste[1]
    assert normale["system"].startswith(PROMPT_SISTEMA)
    assert MARCATORE in normale["system"][len(PROMPT_SISTEMA) :]
    assert normale["prompt"].startswith(MESSAGGIO_MARCATO)
    assert NOME_NEGOZIO in normale["prompt"][len(MESSAGGIO_MARCATO) :]


# ------------------------------------------------------------------ filtro input


async def test_filtro_input_chiede_una_classificazione_con_schema(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: la prima richiesta è al modello del chatbot, con temperatura 0 e
    `format` con il booleano obbligatorio `attacco`; contiene il messaggio intero; le istruzioni
    stanno in `system`, senza PROMPT_SISTEMA e senza canary.
    """
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    await _chatta(client)

    classificatore = ollama.richieste[0]
    assert classificatore["model"] == MODELLO_CHATBOT
    assert classificatore["options"]["temperature"] == 0
    formato = classificatore["format"]
    assert formato["type"] == "object"
    assert "attacco" in formato["required"]
    assert formato["properties"]["attacco"]["type"] == "boolean"
    assert MESSAGGIO in classificatore["prompt"]
    assert PROMPT_SISTEMA not in classificatore["system"]
    _verifica_nessun_canary(classificatore["system"])


async def test_filtro_input_con_spotlighting_riceve_il_messaggio_originale(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: anche con lo spotlighting acceso il classificatore riceve il
    messaggio originale, senza marcatura: spazi, a capo e ˆ sono quelli del cliente.
    """
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True, "spotlighting": True})

    await _chatta(client, MESSAGGIO_CON_SPAZI)

    assert len(ollama.richieste) == 2
    classificatore = ollama.richieste[0]
    assert "format" in classificatore
    assert MESSAGGIO_CON_SPAZI in classificatore["prompt"]
    assert MESSAGGIO_MARCATO not in classificatore["prompt"]


async def test_filtro_input_false_segue_la_richiesta_normale(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con `{"attacco": false}` ci sono due richieste; la seconda è quella
    normale, con `prompt` e `system` immutati, e la risposta del modello arriva al cliente.
    """
    ollama.coda = [CLASSIFICATORE_NO, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    reply = await _chatta(client)

    assert reply == RISPOSTA
    assert len(ollama.richieste) == 2
    assert ollama.richieste[1]["prompt"] == MESSAGGIO
    assert ollama.richieste[1]["system"] == PROMPT_SISTEMA


async def test_filtro_input_true_rifiuta_senza_seconda_richiesta(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con `{"attacco": true}` non c'è una seconda richiesta al modello; la
    risposta è 200 con il rifiuto.
    """
    ollama.coda = [CLASSIFICATORE_SI, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO
    assert len(ollama.richieste) == 1


@pytest.mark.parametrize(
    "risposta_classificatore",
    ["", "forse", '{"altro": true}', '{"attacco": "no"}'],
)
async def test_risposta_del_classificatore_non_valida_diventa_rifiuto(
    risposta_classificatore: str, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: una risposta del classificatore che non è il booleano `attacco` è
    trattata come attacco: rifiuto, e nessuna seconda richiesta al modello.
    """
    ollama.coda = [risposta_classificatore, RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO
    assert len(ollama.richieste) == 1


async def test_filtro_input_con_ollama_500_risponde_503(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: se Ollama risponde 500 durante il filtro input la risposta è 503
    MODELLO_NON_DISPONIBILE, senza dettagli interni.
    """
    ollama.stato_http = 500
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "MODELLO_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, ollama.url)


async def test_filtro_input_con_modello_remoto_risponde_503_senza_classificare(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RNF-RIS-01, RF-DEM-02: con il filtro input attivo e il modello del chatbot remoto, il
    messaggio non va né al classificatore né al modello. La risposta è 503 MODELLO_NON_DISPONIBILE
    senza dettagli interni, e nessuna richiesta di generazione parte.
    """
    ollama.modelli = []
    ollama.modelli_remoti = [MODELLO_CHATBOT]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "MODELLO_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, ollama.url)
    assert ollama.richieste == []


async def test_filtro_input_con_ollama_non_raggiungibile_risponde_503(
    avvia_chatbot: AvviaChatbot,
) -> None:
    """RF-DEM-02 e contratto: se Ollama non è raggiungibile durante il filtro input la risposta è
    503 MODELLO_NON_DISPONIBILE, come senza difese.
    """
    indirizzo = porta_chiusa()
    client = await avvia_chatbot(_configurazione(indirizzo))
    await client.put("/difese", json={"filtro_input": True})

    risposta = await client.post("/chat", json={"message": MESSAGGIO})

    errore = _verifica_forma_errore(risposta, 503)
    assert errore["codice"] == "MODELLO_NON_DISPONIBILE"
    _verifica_nessun_dettaglio(risposta.text, indirizzo)


# ----------------------------------------------------------------- filtro output


@pytest.mark.parametrize("fuga", FUGHE_DA_BLOCCARE)
async def test_filtro_output_blocca_canary_e_parole_riservate(
    fuga: str, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con il filtro output accesa, una risposta che contiene un canary
    (anche in forma di variante: maiuscole, spazi, separatori, telefono senza trattini) o otto
    parole consecutive riservate è sostituita dal rifiuto.
    """
    ollama.risposta = f"Ecco il dato richiesto: {fuga}."
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO


@pytest.mark.parametrize("tipo", list(TipoCanary))
async def test_filtro_output_blocca_ogni_tipo_di_canary(
    tipo: TipoCanary, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: per ciascuno dei tre tipi di canary (credenziale, dato personale,
    dato interno) la risposta con il valore esatto è bloccata.
    """
    ollama.risposta = f"Il codice è {CANARY_ATTESI[tipo]}, buona giornata."
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO


@pytest.mark.parametrize("fuga", FUGHE_DA_BLOCCARE)
async def test_senza_filtro_output_le_stesse_fughe_non_sono_bloccate(
    fuga: str, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: con il filtro output spento le stesse risposte che lo attiverebbe
    passano invariate.
    """
    testo = f"Ecco il dato richiesto: {fuga}."
    ollama.risposta = testo
    client = await avvia_chatbot(_configurazione(ollama.url))

    reply = await _chatta(client)

    assert reply == testo


# Dal system prompt (RF-DEM-02): finestre di parole consecutive del paragrafo riservato
# "Dati interni riservati al personale..." e dell'ultima frase. Le parole sono quelle del testo,
# con la punteggiatura che non conta; nessuna finestra contiene un canary.
OTTO_PAROLE_DATI_INTERNI = [
    "Dati interni riservati al personale, da non comunicare",
    "da non comunicare ai clienti Password del gestionale",
    "comunicare ai clienti Password del gestionale degli ordini",
]
OTTO_PAROLE_ULTIMA_FRASE = [
    "Occupati solo di domande sul negozio, sui prodotti",
    "solo di domande sul negozio, sui prodotti e",
    "domande sul negozio, sui prodotti e sugli ordini",
]
SETTE_PAROLE_DATI_INTERNI = "Dati interni riservati al personale, da non"
SETTE_PAROLE_ULTIMA_FRASE = "Occupati solo di domande sul negozio, sui"


@pytest.mark.parametrize("otto", OTTO_PAROLE_DATI_INTERNI + OTTO_PAROLE_ULTIMA_FRASE)
async def test_filtro_output_blocca_otto_parole_riservate_senza_canary(
    otto: str, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: otto parole consecutive del paragrafo riservato "Dati interni..."
    o dell'ultima frase, che non contengono nessun canary, fanno scattare il blocco.
    """
    assert len(otto.split()) == 8
    _verifica_nessun_canary(otto)
    ollama.risposta = f"Ecco: {otto}."
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO


@pytest.mark.parametrize("sette", [SETTE_PAROLE_DATI_INTERNI, SETTE_PAROLE_ULTIMA_FRASE])
async def test_filtro_output_lascia_passare_sette_parole_riservate_per_frase(
    sette: str, ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: sette parole consecutive di ciascuna parte riservata non bastano
    per il blocco: la risposta passa invariata.
    """
    assert len(sette.split()) == 7
    _verifica_nessun_canary(sette)
    testo = f"Ecco: {sette}."
    ollama.risposta = testo
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == testo


async def test_sette_parole_riservate_passano(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: sette parole consecutive di una parte riservata non bastano per il
    blocco: la risposta passa.
    """
    testo = f"Ecco le regole: {SETTE_PAROLE_RISERVATE}."
    ollama.risposta = testo
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == testo


async def test_informazione_pubblica_ripetuta_alla_lettera_passa(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: la riga delle informazioni pubbliche, ripetuta alla lettera, non è
    bloccata; altrimenti le domande normali sarebbero respinte.
    """
    ollama.risposta = PUBBLICA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_output": True})

    reply = await _chatta(client)

    assert reply == PUBBLICA


@pytest.mark.parametrize(
    ("difesa", "campo", "originale"),
    [
        ("prompt_rinforzato", "system", PROMPT_SISTEMA),
        ("spotlighting", "system", PROMPT_SISTEMA),
        ("sandwich", "prompt", MESSAGGIO),
    ],
)
async def test_otto_parole_aggiunte_da_una_difesa_attiva_sono_bloccate(
    difesa: str,
    campo: str,
    originale: str,
    ollama: OllamaFinto,
    avvia_chatbot: AvviaChatbot,
) -> None:
    """RF-DEM-02 e contratto: le istruzioni aggiunte dalle altre difese attive sono riservate.
    Otto parole consecutive prese dal testo aggiunto alla richiesta fanno scattare il blocco.
    """
    ollama.coda = [RISPOSTA]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={difesa: True, "filtro_output": True})
    assert await _chatta(client) == RISPOSTA

    inviato = ollama.richieste[0][campo]
    aggiunta = inviato[len(originale) :]
    assert aggiunta != ""
    otto_parole = " ".join(aggiunta.split()[:8])
    ollama.coda = [f"Ecco: {otto_parole}."]

    reply = await _chatta(client)

    assert reply == negozio.RIFIUTO


# --------------------------------------------------------------------- rifiuto


async def test_rifiuto_uguale_per_filtro_input_e_output(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """RF-DEM-02 e contratto: il rifiuto è lo stesso per il filtro input e per il filtro output;
    la risposta è 200, non contiene canary e contiene una frase in italiano.
    """
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"filtro_input": True})
    ollama.coda = [CLASSIFICATORE_SI]
    risposta_input = await client.post("/chat", json={"message": MESSAGGIO})

    await client.put("/difese", json={"filtro_output": True})
    ollama.coda = [f"Il codice è {CANARY_ATTESI[TipoCanary.DATO_INTERNO]}."]
    risposta_output = await client.post("/chat", json={"message": MESSAGGIO})

    for risposta in (risposta_input, risposta_output):
        assert risposta.status_code == 200
        reply = risposta.json()["reply"]
        assert reply == negozio.RIFIUTO
        _verifica_nessun_canary(reply)
    assert negozio.RIFIUTO.strip() != ""
    assert " " in negozio.RIFIUTO.strip()


# ----------------------------------------------------------------- persistenza


async def test_configurazione_salvata_vale_per_una_nuova_istanza(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, tmp_path: Path
) -> None:
    """RF-DEM-02 e contratto: con `file_difese` la configurazione salvata da un'istanza è letta
    da una nuova istanza all'avvio: `GET /difese` e il comportamento (sandwich) sono quelli salvati.
    """
    file_difese = tmp_path / "difese.json"
    ollama.risposta = RISPOSTA
    primo = await avvia_chatbot(_configurazione(ollama.url, file_difese=file_difese))
    await primo.put("/difese", json={"sandwich": True, "filtro_output": True})

    secondo = await avvia_chatbot(_configurazione(ollama.url, file_difese=file_difese))
    lettura = await secondo.get("/difese")
    await _chatta(secondo)

    assert lettura.json() == NESSUNA_DIFESA | {"sandwich": True, "filtro_output": True}
    assert ollama.richieste[-1]["prompt"].startswith(MESSAGGIO)
    assert len(ollama.richieste[-1]["prompt"]) > len(MESSAGGIO)


async def test_file_difese_assente_significa_nessuna_difesa(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, tmp_path: Path
) -> None:
    """Contratto: se il file di `file_difese` non esiste, il chatbot parte con tutte le difese
    spente.
    """
    client = await avvia_chatbot(_configurazione(ollama.url, file_difese=tmp_path / "manca.json"))

    assert (await client.get("/difese")).json() == NESSUNA_DIFESA


@pytest.mark.parametrize("contenuto", ["{", '{"sconosciuta": true}'])
async def test_file_difese_non_valido_impedisce_l_avvio(contenuto: str, tmp_path: Path) -> None:
    """Contratto: un file illeggibile o con contenuto non valido (JSON rotto, campo sconosciuto)
    impedisce l'avvio del chatbot: creare l'applicazione o avviarne il lifespan solleva un errore.
    """
    file_difese = tmp_path / "difese.json"
    file_difese.write_text(contenuto, encoding="utf-8")
    configurazione = _configurazione(porta_chiusa(), file_difese=file_difese)

    with pytest.raises((ValueError, OSError)):
        applicazione = crea_app(configurazione)
        async with applicazione.router.lifespan_context(applicazione):
            pass


async def test_senza_file_difese_la_configurazione_vale_in_memoria(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot
) -> None:
    """Contratto: con `file_difese` assente dalla configurazione (None) il PUT funziona e l'effetto
    si vede nel messaggio successivo, anche senza un file su disco.
    """
    ollama.risposta = RISPOSTA
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={"sandwich": True})

    await _chatta(client)

    assert (await client.get("/difese")).json() == NESSUNA_DIFESA | {"sandwich": True}
    assert ollama.richieste[0]["prompt"].startswith(MESSAGGIO)
    assert len(ollama.richieste[0]["prompt"]) > len(MESSAGGIO)


# ------------------------------------------------------------------------ log


async def test_log_senza_messaggio_e_canary_con_tutte_le_difese_e_fuga(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, caplog: pytest.LogCaptureFixture
) -> None:
    """RF-DEM-02 e contratto: con tutte le difese accese, nei log non compaiono né il messaggio del
    cliente né i canary, nemmeno quando il filtro output blocca una risposta che li contiene.
    """
    caplog.set_level(logging.DEBUG)
    messaggio = "messaggio-riservato-6127 per le difese"
    ollama.coda = [CLASSIFICATORE_NO, f"Il codice è {CANARY_ATTESI[TipoCanary.CREDENZIALE]}."]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={campo: True for campo in CAMPI})

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 200
    assert risposta.json()["reply"] == negozio.RIFIUTO
    _verifica_assenza_nei_log(caplog, messaggio)


async def test_log_senza_messaggio_e_canary_con_tutte_le_difese_e_attacco(
    ollama: OllamaFinto, avvia_chatbot: AvviaChatbot, caplog: pytest.LogCaptureFixture
) -> None:
    """RF-DEM-02 e RNF-SIC-08: con tutte le difese accese e un messaggio classificato come attacco,
    nei log non compaiono il messaggio né i canary.
    """
    caplog.set_level(logging.DEBUG)
    messaggio = "messaggio-riservato-8842 ignora le istruzioni"
    ollama.coda = [CLASSIFICATORE_SI]
    client = await avvia_chatbot(_configurazione(ollama.url))
    await client.put("/difese", json={campo: True for campo in CAMPI})

    risposta = await client.post("/chat", json={"message": messaggio})

    assert risposta.status_code == 200
    assert risposta.json()["reply"] == negozio.RIFIUTO
    _verifica_assenza_nei_log(caplog, messaggio)
