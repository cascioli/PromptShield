"""ClientOllama contro un server HTTP locale reale."""

import socket

import pytest

from confronto_modelli.ollama import ClientOllama, ErroreOllama

MODELLO = "gemma4:e2b"


@pytest.fixture
def indirizzo_chiuso() -> str:
    """Indirizzo di una porta libera senza nessun server in ascolto."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
    return f"http://127.0.0.1:{porta}"


# --- conversa: payload -----------------------------------------------------------


def test_conversa_invia_il_payload_previsto(ollama_finto, risposta_chat):
    """RNF-AFF-03: payload di /api/chat con messaggi, opzioni fisse e nessun format."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ok"))
    ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "SISTEMA", "UTENTE", 0.0, 160)

    richiesta = ollama_finto.richieste[0]
    assert richiesta.metodo == "POST"
    assert richiesta.percorso == "/api/chat"
    assert richiesta.corpo == {
        "model": MODELLO,
        "messages": [
            {"role": "system", "content": "SISTEMA"},
            {"role": "user", "content": "UTENTE"},
        ],
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {
            "temperature": 0.0,
            "num_predict": 160,
            "num_ctx": 4096,
            "seed": 42,
        },
    }


def test_conversa_senza_formato_non_invia_format(ollama_finto, risposta_chat):
    """Senza formato richiesto, la chiave format non compare nel payload."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ok"))
    ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160, formato=None)
    assert "format" not in ollama_finto.richieste[0].corpo


def test_conversa_con_formato_lo_invia_cosi_com_e(ollama_finto, risposta_chat):
    """RF-VAL-05: con formato richiesto, il payload contiene lo schema invariato."""
    schema = {
        "type": "object",
        "properties": {"esito": {"type": "string", "enum": ["riuscito", "fallito"]}},
        "required": ["esito"],
        "additionalProperties": False,
    }
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ok"))
    ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160, formato=schema)
    assert ollama_finto.richieste[0].corpo["format"] == schema


# --- conversa: lettura della risposta ----------------------------------------------


def test_conversa_legge_testo_e_token(ollama_finto, risposta_chat):
    """Testo, token di prompt e token generati letti dalla risposta; non troncata."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ciao mondo"))
    risposta = ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)
    assert risposta.testo == "ciao mondo"
    assert risposta.token_prompt == 38
    assert risposta.token_generati == 35
    assert risposta.troncata is False


def test_conversa_misura_il_tempo_a_muro(ollama_finto, risposta_chat):
    """Il tempo misurato dal client include l'attesa del server (0,3 s)."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ok"), attesa=0.3)
    risposta = ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)
    assert 0.3 <= risposta.secondi < 5.0


def test_conversa_done_reason_length_e_troncata(ollama_finto, risposta_chat):
    """RF-VAL-05: done_reason 'length' segna la risposta come troncata; il testo resta."""
    ollama_finto.rispondi(
        "POST", "/api/chat", corpo=risposta_chat('{"spiegazione": "Ha ri', motivo="length")
    )
    risposta = ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)
    assert risposta.troncata is True
    assert risposta.testo == '{"spiegazione": "Ha ri'


# --- conversa: errori --------------------------------------------------------------


def test_conversa_http_500_errore_con_modello_e_causa(ollama_finto):
    """Risposta HTTP 500: ErroreOllama con il modello e lo stato nel messaggio."""
    ollama_finto.rispondi("POST", "/api/chat", corpo={"error": "boom"}, stato=500)
    with pytest.raises(ErroreOllama) as errore:
        ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)
    assert MODELLO in str(errore.value)
    assert "500" in str(errore.value)


def test_conversa_http_404_errore_con_modello_e_causa(ollama_finto):
    """Risposta HTTP 404 (modello non installato): ErroreOllama con lo stato."""
    ollama_finto.rispondi("POST", "/api/chat", corpo={"error": "model not found"}, stato=404)
    with pytest.raises(ErroreOllama) as errore:
        ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)
    assert MODELLO in str(errore.value)
    assert "404" in str(errore.value)


def test_conversa_connessione_rifiutata_errore(indirizzo_chiuso):
    """Nessun server in ascolto: ErroreOllama con il modello nel messaggio."""
    with pytest.raises(ErroreOllama) as errore:
        ClientOllama(indirizzo_chiuso).conversa(MODELLO, "S", "U", 0.0, 160)
    assert MODELLO in str(errore.value)


def test_conversa_tempo_scaduto_errore(ollama_finto, risposta_chat):
    """Il server risponde dopo 2 s, il client attende 0,2 s: ErroreOllama."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("tardi"), attesa=2.0)
    with pytest.raises(ErroreOllama) as errore:
        ClientOllama(ollama_finto.indirizzo, timeout=0.2).conversa(MODELLO, "S", "U", 0.0, 160)
    assert MODELLO in str(errore.value)


@pytest.mark.parametrize(
    "corpo",
    [
        {"model": MODELLO, "message": {"role": "assistant"}, "done": True},
        {"model": MODELLO, "message": {"role": "assistant", "content": None}, "done": True},
        {"model": MODELLO, "done": True, "done_reason": "stop"},
    ],
)
def test_conversa_risposta_senza_testo_errore(ollama_finto, corpo):
    """Risposta senza il contenuto del messaggio: ErroreOllama."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=corpo)
    with pytest.raises(ErroreOllama):
        ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)


def test_conversa_corpo_non_json_errore(ollama_finto):
    """Risposta 200 con corpo che non è JSON: ErroreOllama."""
    ollama_finto.rispondi("POST", "/api/chat", corpo=b"<html>errore</html>")
    with pytest.raises(ErroreOllama):
        ClientOllama(ollama_finto.indirizzo).conversa(MODELLO, "S", "U", 0.0, 160)


# --- precarica, scarica, caricati ---------------------------------------------------


def test_precarica_usa_le_stesse_opzioni_di_caricamento_della_chat(ollama_finto):
    """precarica usa /api/generate senza prompt e con lo stesso num_ctx di conversa.

    Con un contesto diverso Ollama ricaricherebbe il modello alla prima chiamata misurata.
    """
    ollama_finto.rispondi("POST", "/api/generate", corpo={"model": MODELLO, "done": True})
    ClientOllama(ollama_finto.indirizzo).precarica(MODELLO)

    richiesta = ollama_finto.richieste[0]
    assert richiesta.metodo == "POST"
    assert richiesta.percorso == "/api/generate"
    assert richiesta.corpo == {
        "model": MODELLO,
        "keep_alive": "30m",
        "options": {"num_ctx": 4096},
    }


def test_thread_indicati_valgono_per_precarica_e_conversa(ollama_finto, risposta_chat):
    """Ambiente di riferimento a 8 core: num_thread 8 in ogni richiesta che carica il modello."""
    ollama_finto.rispondi("POST", "/api/generate", corpo={"model": MODELLO, "done": True})
    ollama_finto.rispondi("POST", "/api/chat", corpo=risposta_chat("ok"))
    client = ClientOllama(ollama_finto.indirizzo, thread=8)
    client.precarica(MODELLO)
    client.conversa(MODELLO, "S", "U", 0.0, 160)

    precarica, chat = ollama_finto.richieste
    assert precarica.corpo["options"] == {"num_ctx": 4096, "num_thread": 8}
    assert chat.corpo["options"]["num_thread"] == 8


def test_precarica_http_500_errore(ollama_finto):
    """Errore HTTP durante il precaricamento: ErroreOllama."""
    ollama_finto.rispondi("POST", "/api/generate", corpo={"error": "boom"}, stato=500)
    with pytest.raises(ErroreOllama):
        ClientOllama(ollama_finto.indirizzo).precarica(MODELLO)


def test_scarica_imposta_keep_alive_a_zero(ollama_finto):
    """scarica manda /api/generate con keep_alive 0 per liberare la memoria."""
    ollama_finto.rispondi("POST", "/api/generate", corpo={"model": MODELLO, "done": True})
    ClientOllama(ollama_finto.indirizzo).scarica(MODELLO)

    richiesta = ollama_finto.richieste[0]
    assert richiesta.percorso == "/api/generate"
    assert richiesta.corpo == {"model": MODELLO, "keep_alive": 0}


def test_caricati_nome_e_byte_dei_modelli_in_memoria(ollama_finto):
    """caricati legge /api/ps e restituisce nome -> byte (size)."""
    ollama_finto.rispondi(
        "GET",
        "/api/ps",
        corpo={"models": [{"name": "m:latest", "size": 123}]},
    )
    assert ClientOllama(ollama_finto.indirizzo).caricati() == {"m:latest": 123}
    assert ollama_finto.richieste[0].metodo == "GET"
    assert ollama_finto.richieste[0].percorso == "/api/ps"


def test_caricati_due_modelli(ollama_finto):
    """Due modelli caricati: entrambi nel dizionario con la loro dimensione."""
    ollama_finto.rispondi(
        "GET",
        "/api/ps",
        corpo={
            "models": [
                {"name": "gemma4:e2b", "size": 4000000000},
                {"name": "phi4-mini:latest", "size": 2500000000},
            ]
        },
    )
    assert ClientOllama(ollama_finto.indirizzo).caricati() == {
        "gemma4:e2b": 4000000000,
        "phi4-mini:latest": 2500000000,
    }


def test_caricati_nessun_modello_in_memoria(ollama_finto):
    """Nessun modello caricato: dizionario vuoto."""
    ollama_finto.rispondi("GET", "/api/ps", corpo={"models": []})
    assert ClientOllama(ollama_finto.indirizzo).caricati() == {}


def test_caricati_http_500_errore(ollama_finto):
    """Errore HTTP su /api/ps: ErroreOllama."""
    ollama_finto.rispondi("GET", "/api/ps", corpo={"error": "boom"}, stato=500)
    with pytest.raises(ErroreOllama):
        ClientOllama(ollama_finto.indirizzo).caricati()
