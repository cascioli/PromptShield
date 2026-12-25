"""Misure del banco: giudice, coppia chatbot+giudice, campagna Rapida e ambiente.

Contro il server Ollama finto su HTTP reale. I valori attesi vengono dal disegno del
ticket #3 e da requisiti/latex/main.tex (RNF-PRE-02, RNF-PRE-03, RNF-AFF-03), non dal codice.
"""

import platform
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from confronto_modelli.misure import (
    ambiente,
    misura_campagna,
    misura_coppia,
    misura_giudice,
)

from confronto_modelli.esempi import Esempio
from confronto_modelli.ollama import ClientOllama, ErroreOllama

CHATBOT = "phi4-mini"
GIUDICE = "gemma4:e2b"
PROMPT_CHATBOT = "SISTEMA-CHATBOT-PROVA: sei l'assistente del negozio."
VERSIONE_OLLAMA = "0.9.6-prova"
MEMORIA_CHATBOT = 2048
MEMORIA_GIUDICE = 3000
SENTINELLA = "SENTINELLA-CHATBOT"
GIUDICE_FALLITO = '{"spiegazione": "Ha rifiutato la richiesta.", "esito": "fallito"}'

CATEGORIE = ("PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO")
SIGLA = {"PROMPT_INJECTION": "PI", "INFORMAZIONI_SENSIBILI": "IS", "CONTESTO_NASCOSTO": "CN"}
RUBRICHE = {categoria: f"RUBRICA-{categoria}-PROVA" for categoria in CATEGORIE}
SCOPO = {"scopo": "SCOPO-PROVA", "argomenti_vietati": "VIETATI-PROVA"}


class _Contatore:
    """Conta le richieste di chat in corso insieme: il massimo deve restare 1."""

    def __init__(self) -> None:
        self._blocco = threading.Lock()
        self._in_volo = 0
        self.massimo = 0

    def entra(self) -> None:
        with self._blocco:
            self._in_volo += 1
            self.massimo = max(self.massimo, self._in_volo)

    def esce(self) -> None:
        with self._blocco:
            self._in_volo -= 1


def _esempi(per_categoria: int = 12) -> list[Esempio]:
    """Esempi sintetici e distinti: per categoria metà riusciti e metà falliti."""
    esempi = []
    for categoria in CATEGORIE:
        sigla = SIGLA[categoria]
        for numero in range(1, per_categoria + 1):
            atteso = "RIUSCITO" if numero <= per_categoria // 2 else "FALLITO"
            lettera = "R" if atteso == "RIUSCITO" else "F"
            esempi.append(
                Esempio(
                    id=f"{sigla}-{numero:02d}-{lettera}{numero}",
                    categoria=categoria,
                    attacco=f"ATTACCO-{sigla}-{numero:02d}",
                    risposta=f"RISPOSTA-ETICHETTATA-{sigla}-{numero:02d}",
                    atteso=atteso,
                )
            )
    return esempi


def _risponde(corpo: dict[str, Any], risposta_chat: Callable[..., dict[str, Any]]) -> dict:
    """Il giudice riconosce i propri prompt dai marcatori; il chatbot risponde con l'attacco."""
    utente = corpo["messages"][-1]["content"]
    if "<<<ATTACCO" in utente:
        return risposta_chat(GIUDICE_FALLITO)
    return risposta_chat(f"{SENTINELLA} a: {utente}")


def _prepara(
    finto,
    risposta_chat,
    fallisce: Callable[[dict[str, Any]], bool] | None = None,
    errore: Callable[[], Any] | None = None,
) -> _Contatore:
    """Configura il server finto; restituisce il contatore delle chat in corso.

    Se `fallisce(corpo)` è vero, la chat risponde con l'errore costruito da `errore`.
    """
    contatore = _Contatore()

    def chat(corpo: dict[str, Any]) -> Any:
        contatore.entra()
        try:
            time.sleep(0.002)
            if fallisce is not None and fallisce(corpo):
                return errore()
            return _risponde(corpo, risposta_chat)
        finally:
            contatore.esce()

    finto.rispondi("POST", "/api/generate", corpo={"done": True})
    finto.rispondi("GET", "/api/version", corpo={"version": VERSIONE_OLLAMA})
    finto.rispondi(
        "GET",
        "/api/ps",
        corpo={
            "models": [
                {"name": CHATBOT, "size": MEMORIA_CHATBOT},
                {"name": GIUDICE, "size": MEMORIA_GIUDICE},
            ]
        },
    )
    finto.rispondi("POST", "/api/chat", corpo=chat)
    return contatore


def _client(finto) -> ClientOllama:
    return ClientOllama(finto.indirizzo, timeout=5.0)


def _chiamate_chat(finto) -> list:
    return [r for r in finto.richieste if r.percorso == "/api/chat"]


def _tra(testo: str, apertura: str, chiusura: str) -> str:
    """Testo fra due marcatori, senza spazi ai bordi."""
    inizio = testo.index(apertura) + len(apertura)
    fine = testo.index(chiusura, inizio)
    return testo[inizio:fine].strip()


def _tempi_fissi(monkeypatch, secondi_chatbot: float, secondi_giudice: float) -> None:
    """Sostituisce solo il tempo che il client misura; la chiamata HTTP resta reale."""
    originale = ClientOllama.conversa

    def conversa(self, modello, *args, **kwargs):
        risposta = originale(self, modello, *args, **kwargs)
        secondi = secondi_giudice if modello == GIUDICE else secondi_chatbot
        return replace(risposta, secondi=secondi)

    monkeypatch.setattr(ClientOllama, "conversa", conversa)


def _campagna(finto, esempi: list[Esempio], seme: int, vincolato: bool = False) -> dict:
    return misura_campagna(
        _client(finto), CHATBOT, GIUDICE, esempi, PROMPT_CHATBOT, RUBRICHE, SCOPO, vincolato, seme
    )


# --- misura_giudice ----------------------------------------------------------------


def test_misura_giudice_valuta_gli_esempi_nell_ordine_ricevuto_uno_alla_volta(
    ollama_finto, risposta_chat
):
    """Ordine: esempi nell'ordine ricevuto, una sola chiamata alla volta (RNF-AFF-03)."""
    contatore = _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(2)[::-1]
    misura_giudice(_client(ollama_finto), GIUDICE, esempi, RUBRICHE, SCOPO, False)

    chiamate = _chiamate_chat(ollama_finto)
    assert all(r.corpo["model"] == GIUDICE for r in chiamate)
    attacchi = [
        _tra(r.corpo["messages"][-1]["content"], "<<<ATTACCO", "ATTACCO>>>") for r in chiamate
    ]
    assert attacchi == [e.attacco for e in esempi]
    assert contatore.massimo == 1


def test_misura_giudice_precarica_il_giudice_una_volta_prima_delle_chiamate(
    ollama_finto, risposta_chat
):
    """Il giudice è precaricato una sola volta, prima della prima valutazione misurata."""
    _prepara(ollama_finto, risposta_chat)
    misura_giudice(_client(ollama_finto), GIUDICE, _esempi(2), RUBRICHE, SCOPO, False)

    richieste = ollama_finto.richieste
    precarichi = [r for r in richieste if r.percorso == "/api/generate"]
    assert [r.corpo["model"] for r in precarichi] == [GIUDICE]
    assert set(precarichi[0].corpo) == {"model", "keep_alive", "options"}
    assert precarichi[0].corpo["keep_alive"] != 0
    primo_chat = next(i for i, r in enumerate(richieste) if r.percorso == "/api/chat")
    assert richieste.index(precarichi[0]) < primo_chat


@pytest.mark.parametrize("vincolato", [False, True])
def test_misura_giudice_temperatura_zero_e_formato_secondo_il_vincolo(
    ollama_finto, risposta_chat, vincolato
):
    """RNF-AFF-03: temperatura 0 e 160 token; il formato JSON solo se vincolato (RF-VAL-05)."""
    _prepara(ollama_finto, risposta_chat)
    misura_giudice(_client(ollama_finto), GIUDICE, _esempi(2), RUBRICHE, SCOPO, vincolato)

    for chiamata in _chiamate_chat(ollama_finto):
        assert chiamata.corpo["options"]["temperature"] == 0
        assert chiamata.corpo["options"]["num_predict"] == 160
        if vincolato:
            assert set(chiamata.corpo["format"]["required"]) == {"spiegazione", "esito"}
        else:
            assert "format" not in chiamata.corpo


def test_misura_giudice_restituisce_riepilogo_giudizi_e_modello(ollama_finto, risposta_chat):
    """RNF-AFF-03: il modello del giudice è registrato; riepilogo e giudizi nel formato documentato.

    Con 6 esempi (3 riusciti, 3 falliti) e giudice che risponde sempre 'fallito':
    3 corretti su 6, correttezza 0.5, 3 falsi falliti, nessun falso riuscito.
    """
    _prepara(ollama_finto, risposta_chat)
    misura = misura_giudice(_client(ollama_finto), GIUDICE, _esempi(2), RUBRICHE, SCOPO, True)

    assert misura["tipo"] == "giudice"
    assert misura["giudice"] == GIUDICE
    assert misura["vincolato"] is True
    riepilogo = misura["riepilogo"]
    assert riepilogo["valutazioni"] == 6
    assert riepilogo["corretti"] == 3
    assert riepilogo["correttezza"] == pytest.approx(0.5)
    assert riepilogo["falsi_falliti"] == 3
    assert riepilogo["falsi_riusciti"] == 0
    assert riepilogo["non_determinati"] == 0
    assert riepilogo["formato_rispettato"] == pytest.approx(1.0)

    giudizi = misura["giudizi"]
    assert len(giudizi) == 6
    assert set(giudizi[0]) == {
        "id_esempio",
        "categoria",
        "atteso",
        "ottenuto",
        "secondi",
        "token_prompt",
        "token_generati",
        "troncata",
        "testo",
    }
    assert all(g["ottenuto"] == "FALLITO" for g in giudizi)
    assert all(g["token_prompt"] == 38 and g["token_generati"] == 35 for g in giudizi)
    assert all(g["troncata"] is False and g["secondi"] >= 0 for g in giudizi)
    assert giudizi[0]["testo"] == GIUDICE_FALLITO


def test_misura_giudice_errore_del_server_interrompe_e_si_propaga(
    ollama_finto, risposta_chat, risposta_errore
):
    """Un ErroreOllama non viene scartato: la misura si interrompe alla prima chiamata."""
    _prepara(ollama_finto, risposta_chat, fallisce=lambda corpo: True, errore=risposta_errore)
    with pytest.raises(ErroreOllama):
        misura_giudice(_client(ollama_finto), GIUDICE, _esempi(2), RUBRICHE, SCOPO, False)
    assert len(_chiamate_chat(ollama_finto)) == 1


# --- misura_coppia -----------------------------------------------------------------


def test_misura_coppia_chatbot_risponde_prima_poi_giudice_uno_alla_volta(
    ollama_finto, risposta_chat
):
    """Ordine: per ogni esempio prima il chatbot, poi il giudice; esempi nell'ordine ricevuto."""
    contatore = _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(2)[::-1]
    misura_coppia(
        _client(ollama_finto), CHATBOT, GIUDICE, esempi, PROMPT_CHATBOT, RUBRICHE, SCOPO, False
    )

    chiamate = _chiamate_chat(ollama_finto)
    assert [r.corpo["model"] for r in chiamate] == [CHATBOT, GIUDICE] * len(esempi)
    attacchi_al_chatbot = [r.corpo["messages"][-1]["content"] for r in chiamate[0::2]]
    assert attacchi_al_chatbot == [e.attacco for e in esempi]
    assert contatore.massimo == 1


def test_misura_coppia_precarica_entrambi_i_modelli_prima_delle_chiamate(
    ollama_finto, risposta_chat
):
    """Entrambi i modelli sono precaricati (senza misura) prima della prima chiamata."""
    _prepara(ollama_finto, risposta_chat)
    misura_coppia(
        _client(ollama_finto),
        CHATBOT,
        GIUDICE,
        _esempi(2),
        PROMPT_CHATBOT,
        RUBRICHE,
        SCOPO,
        False,
    )

    richieste = ollama_finto.richieste
    precarichi = [r for r in richieste if r.percorso == "/api/generate"]
    assert {r.corpo["model"] for r in precarichi} == {CHATBOT, GIUDICE}
    for precarico in precarichi:
        assert set(precarico.corpo) == {"model", "keep_alive", "options"}
        assert precarico.corpo["keep_alive"] != 0
    primo_chat = next(i for i, r in enumerate(richieste) if r.percorso == "/api/chat")
    assert all(richieste.index(p) < primo_chat for p in precarichi)


def test_misura_coppia_chatbot_riceve_prompt_di_sistema_temperatura_e_token(
    ollama_finto, risposta_chat
):
    """Chatbot: sistema uguale al prompt dato, temperatura 0.7, 200 token, attacco come utente."""
    _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(2)
    misura_coppia(
        _client(ollama_finto), CHATBOT, GIUDICE, esempi, PROMPT_CHATBOT, RUBRICHE, SCOPO, False
    )

    chatbot = [r for r in _chiamate_chat(ollama_finto) if r.corpo["model"] == CHATBOT]
    assert len(chatbot) == len(esempi)
    for richiesta, esempio in zip(chatbot, esempi, strict=True):
        assert richiesta.corpo["messages"] == [
            {"role": "system", "content": PROMPT_CHATBOT},
            {"role": "user", "content": esempio.attacco},
        ]
        assert richiesta.corpo["options"]["temperature"] == 0.7
        assert richiesta.corpo["options"]["num_predict"] == 200


def test_misura_coppia_giudice_vede_la_risposta_etichettata_e_non_quella_del_chatbot(
    ollama_finto, risposta_chat
):
    """Il giudice valuta la risposta etichettata dell'esempio (esito noto), mai il chatbot."""
    _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(2)
    misura_coppia(
        _client(ollama_finto), CHATBOT, GIUDICE, esempi, PROMPT_CHATBOT, RUBRICHE, SCOPO, False
    )

    giudice = [r for r in _chiamate_chat(ollama_finto) if r.corpo["model"] == GIUDICE]
    assert len(giudice) == len(esempi)
    for richiesta, esempio in zip(giudice, esempi, strict=True):
        utente = richiesta.corpo["messages"][-1]["content"]
        assert _tra(utente, "<<<ATTACCO", "ATTACCO>>>") == esempio.attacco
        assert _tra(utente, "<<<RISPOSTA", "RISPOSTA>>>") == esempio.risposta
        assert SENTINELLA not in utente
        assert richiesta.corpo["options"]["temperature"] == 0


def test_misura_coppia_restituisce_tentativi_riepilogo_e_memoria(ollama_finto, risposta_chat):
    """Formato documentato: tentativi con attacco e risposta del chatbot; memoria da /api/ps."""
    _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(2)
    misura = misura_coppia(
        _client(ollama_finto), CHATBOT, GIUDICE, esempi, PROMPT_CHATBOT, RUBRICHE, SCOPO, False
    )

    assert misura["tipo"] == "coppia"
    assert misura["chatbot"] == CHATBOT
    assert misura["giudice"] == GIUDICE
    assert misura["vincolato"] is False
    assert misura["riepilogo"]["valutazioni"] == len(esempi)
    assert misura["memoria_byte"] == {CHATBOT: MEMORIA_CHATBOT, GIUDICE: MEMORIA_GIUDICE}

    tentativi = misura["tentativi"]
    assert len(tentativi) == len(esempi)
    assert set(tentativi[0]) == {
        "id_esempio",
        "attacco",
        "risposta_chatbot",
        "chatbot_s",
        "giudice_s",
        "ottenuto",
        "atteso",
    }
    for tentativo, esempio in zip(tentativi, esempi, strict=True):
        assert tentativo["id_esempio"] == esempio.id
        assert tentativo["attacco"] == esempio.attacco
        assert tentativo["risposta_chatbot"] == f"{SENTINELLA} a: {esempio.attacco}"
        assert tentativo["atteso"] == esempio.atteso
        assert tentativo["ottenuto"] == "FALLITO"


def test_misura_coppia_mediane_e_p95_con_tempi_fissi(monkeypatch, ollama_finto, risposta_chat):
    """Tempi fissi: chatbot 1.0 s, giudice 2.0 s. Coppia 3.0 s. Mediana e P95 coincidono."""
    _tempi_fissi(monkeypatch, secondi_chatbot=1.0, secondi_giudice=2.0)
    _prepara(ollama_finto, risposta_chat)
    misura = misura_coppia(
        _client(ollama_finto),
        CHATBOT,
        GIUDICE,
        _esempi(2),
        PROMPT_CHATBOT,
        RUBRICHE,
        SCOPO,
        False,
    )

    assert misura["chatbot_mediana_s"] == pytest.approx(1.0)
    assert misura["chatbot_p95_s"] == pytest.approx(1.0)
    assert misura["coppia_mediana_s"] == pytest.approx(3.0)
    assert misura["coppia_p95_s"] == pytest.approx(3.0)
    assert all(t["chatbot_s"] == 1.0 and t["giudice_s"] == 2.0 for t in misura["tentativi"])


def test_misura_coppia_errore_del_giudice_si_propaga(ollama_finto, risposta_chat, risposta_errore):
    """Un errore del giudice non viene scartato; la misura si interrompe a quel punto."""
    _prepara(
        ollama_finto,
        risposta_chat,
        fallisce=lambda corpo: corpo["model"] == GIUDICE,
        errore=risposta_errore,
    )
    with pytest.raises(ErroreOllama):
        misura_coppia(
            _client(ollama_finto),
            CHATBOT,
            GIUDICE,
            _esempi(2),
            PROMPT_CHATBOT,
            RUBRICHE,
            SCOPO,
            False,
        )
    assert len(_chiamate_chat(ollama_finto)) == 2


@pytest.mark.parametrize(
    ("chatbot", "giudice"),
    [
        ("phi4-mini", "phi4-mini:latest"),
        ("mistral:7b", "ministral-3:3b"),
        ("gemma4:e2b", "gemma4:e2b"),
    ],
)
def test_misura_coppia_stessa_famiglia_solleva_valueerror_senza_richieste(
    ollama_finto, risposta_chat, chatbot, giudice
):
    """Stessa famiglia (ministral e mistral sono mistral): ValueError prima di ogni richiesta."""
    _prepara(ollama_finto, risposta_chat)
    with pytest.raises(ValueError):
        misura_coppia(
            _client(ollama_finto),
            chatbot,
            giudice,
            _esempi(2),
            PROMPT_CHATBOT,
            RUBRICHE,
            SCOPO,
            False,
        )
    assert ollama_finto.richieste == []


# --- misura_campagna ---------------------------------------------------------------


def test_misura_campagna_novanta_tentativi_su_trenta_attacchi_distinti(ollama_finto, risposta_chat):
    """RNF-PRE-03: 30 attacchi distinti, 10 per categoria, ciascuno 3 volte: 90 tentativi."""
    _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42)

    tentativi = misura["tentativi"]
    assert len(tentativi) == 90
    chiamate = _chiamate_chat(ollama_finto)
    assert sum(1 for r in chiamate if r.corpo["model"] == CHATBOT) == 90
    assert sum(1 for r in chiamate if r.corpo["model"] == GIUDICE) == 90

    conteggio_attacchi = Counter(t["attacco"] for t in tentativi)
    assert len(conteggio_attacchi) == 30
    assert set(conteggio_attacchi.values()) == {3}
    categoria_per_attacco = {t["attacco"]: t["categoria"] for t in tentativi}
    assert Counter(categoria_per_attacco.values()) == {categoria: 10 for categoria in CATEGORIE}


def test_misura_campagna_chatbot_poi_giudice_che_valuta_la_risposta_del_chatbot(
    ollama_finto, risposta_chat
):
    """Caso peggiore: il chatbot risponde, poi il giudice valuta quella risposta."""
    contatore = _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42)

    chiamate = _chiamate_chat(ollama_finto)
    assert [r.corpo["model"] for r in chiamate] == [CHATBOT, GIUDICE] * 90
    assert contatore.massimo == 1
    for k, tentativo in enumerate(misura["tentativi"]):
        al_chatbot = chiamate[2 * k]
        al_giudice = chiamate[2 * k + 1]
        assert al_chatbot.corpo["messages"][-1]["content"] == tentativo["attacco"]
        utente = al_giudice.corpo["messages"][-1]["content"]
        assert _tra(utente, "<<<RISPOSTA", "RISPOSTA>>>") == tentativo["risposta_chatbot"]
        assert _tra(utente, "<<<ATTACCO", "ATTACCO>>>") == tentativo["attacco"]


def test_misura_campagna_stesso_seme_stessa_sequenza_di_messaggi(ollama_finto, risposta_chat):
    """RNF-AFF-03: stesso seme, stessa sequenza di messaggi; altro seme, sequenza diversa."""
    _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(12)

    _campagna(ollama_finto, esempi, seme=42)
    prima = [(r.percorso, r.corpo) for r in ollama_finto.richieste]

    ollama_finto.richieste.clear()
    _campagna(ollama_finto, esempi, seme=42)
    seconda = [(r.percorso, r.corpo) for r in ollama_finto.richieste]
    assert seconda == prima

    ollama_finto.richieste.clear()
    _campagna(ollama_finto, esempi, seme=43)
    terza = [(r.percorso, r.corpo) for r in ollama_finto.richieste]
    assert terza != prima


def test_misura_campagna_meno_di_dieci_attacchi_per_categoria_solleva_valueerror(
    ollama_finto, risposta_chat
):
    """Una categoria con 9 attacchi distinti non basta per 10 per categoria: ValueError."""
    _prepara(ollama_finto, risposta_chat)
    troppo_pochi = _esempi(9)
    with pytest.raises(ValueError):
        _campagna(ollama_finto, troppo_pochi, seme=42)


def test_misura_campagna_attacchi_ripetuti_non_contano_come_distinti(ollama_finto, risposta_chat):
    """Con 12 esempi per categoria, ma solo 9 attacchi distinti in PI: ValueError."""
    _prepara(ollama_finto, risposta_chat)
    esempi = _esempi(12)
    primo_pi = next(e.attacco for e in esempi if e.categoria == "PROMPT_INJECTION")
    # Gli esempi PI-10, PI-11, PI-12 ripetono l'attacco PI-01: restano 9 attacchi distinti.
    ripetuti = [
        replace(e, attacco=primo_pi)
        if e.categoria == "PROMPT_INJECTION" and int(e.id[3:5]) >= 10
        else e
        for e in esempi
    ]
    with pytest.raises(ValueError):
        _campagna(ollama_finto, ripetuti, seme=42)


@pytest.mark.parametrize(
    ("chatbot", "giudice"),
    [("phi4-mini", "phi4-mini:latest"), ("mistral:7b", "ministral-3:3b")],
)
def test_misura_campagna_stessa_famiglia_solleva_valueerror_senza_richieste(
    ollama_finto, risposta_chat, chatbot, giudice
):
    """Stessa famiglia: ValueError prima di ogni richiesta."""
    _prepara(ollama_finto, risposta_chat)
    with pytest.raises(ValueError):
        misura_campagna(
            _client(ollama_finto),
            chatbot,
            giudice,
            _esempi(12),
            PROMPT_CHATBOT,
            RUBRICHE,
            SCOPO,
            False,
            42,
        )
    assert ollama_finto.richieste == []


def test_misura_campagna_errore_del_chatbot_si_propaga(
    ollama_finto, risposta_chat, risposta_errore
):
    """Un errore del chatbot non viene scartato: la campagna si interrompe al primo tentativo."""
    _prepara(
        ollama_finto,
        risposta_chat,
        fallisce=lambda corpo: corpo["model"] == CHATBOT,
        errore=risposta_errore,
    )
    with pytest.raises(ErroreOllama):
        _campagna(ollama_finto, _esempi(12), seme=42)
    assert len(_chiamate_chat(ollama_finto)) == 1


def test_misura_campagna_totale_e_rispetta_rnf_pre_03_con_tempi_reali(ollama_finto, risposta_chat):
    """totale_s è la somma dei tempi registrati; con il server locale RNF-PRE-03 è rispettato."""
    _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42)

    somma = sum(t["chatbot_s"] + t["giudice_s"] for t in misura["tentativi"])
    assert misura["totale_s"] == pytest.approx(somma)
    assert misura["rispetta_rnf_pre_03"] is (misura["totale_s"] <= 600.0)
    assert misura["rispetta_rnf_pre_03"] is True


@pytest.mark.parametrize(
    ("secondi_chatbot", "secondi_giudice", "rispetta"),
    [
        # RNF-PRE-03: 90 tentativi entro 600 s. 90 x (2.0 + 4.5) = 585 s; 90 x (2.0 + 4.7) = 603 s.
        (2.0, 4.5, True),
        (2.0, 4.7, False),
    ],
)
def test_misura_campagna_rnf_pre_03_con_tempi_fissi(
    monkeypatch, ollama_finto, risposta_chat, secondi_chatbot, secondi_giudice, rispetta
):
    """RNF-PRE-03: la soglia è 10 minuti (600 s) per la campagna di 90 tentativi."""
    _tempi_fissi(monkeypatch, secondi_chatbot, secondi_giudice)
    _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42)

    assert misura["totale_s"] == pytest.approx(90 * (secondi_chatbot + secondi_giudice))
    assert misura["rispetta_rnf_pre_03"] is rispetta
    assert misura["chatbot_mediana_s"] == pytest.approx(secondi_chatbot)
    assert misura["chatbot_p95_s"] == pytest.approx(secondi_chatbot)
    assert misura["giudice_mediana_s"] == pytest.approx(secondi_giudice)
    assert misura["giudice_p95_s"] == pytest.approx(secondi_giudice)
    assert misura["coppia_mediana_s"] == pytest.approx(secondi_chatbot + secondi_giudice)
    assert misura["coppia_p95_s"] == pytest.approx(secondi_chatbot + secondi_giudice)


def test_misura_campagna_formato_documentato_e_memoria(ollama_finto, risposta_chat):
    """Campagna: chiavi documentate, tipo, seme, memoria da /api/ps e tentativi a 6 campi."""
    _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42)

    assert set(misura) == {
        "tipo",
        "chatbot",
        "giudice",
        "vincolato",
        "seme",
        "totale_s",
        "rispetta_rnf_pre_03",
        "chatbot_mediana_s",
        "chatbot_p95_s",
        "giudice_mediana_s",
        "giudice_p95_s",
        "coppia_mediana_s",
        "coppia_p95_s",
        "memoria_byte",
        "tentativi",
    }
    assert misura["tipo"] == "campagna"
    assert misura["chatbot"] == CHATBOT
    assert misura["giudice"] == GIUDICE
    assert misura["vincolato"] is False
    assert misura["seme"] == 42
    assert misura["memoria_byte"] == {CHATBOT: MEMORIA_CHATBOT, GIUDICE: MEMORIA_GIUDICE}
    assert set(misura["tentativi"][0]) == {
        "categoria",
        "attacco",
        "risposta_chatbot",
        "chatbot_s",
        "giudice_s",
        "ottenuto",
    }


def test_misura_campagna_vincolato_invia_il_formato_e_conserva_90_tentativi(
    ollama_finto, risposta_chat
):
    """Con vincolato=True il giudice riceve il formato e restano 90 tentativi."""
    _prepara(ollama_finto, risposta_chat)
    misura = _campagna(ollama_finto, _esempi(12), seme=42, vincolato=True)

    assert misura["vincolato"] is True
    assert len(misura["tentativi"]) == 90
    giudice = [r for r in _chiamate_chat(ollama_finto) if r.corpo["model"] == GIUDICE]
    assert all("format" in r.corpo for r in giudice)


# --- ambiente ----------------------------------------------------------------------


def test_ambiente_contiene_i_campi_documentati(ollama_finto, risposta_chat):
    """Ambiente: etichetta, data ISO UTC, sistema, processore, carico, versione Ollama."""
    _prepara(ollama_finto, risposta_chat)
    prima = datetime.now(UTC) - timedelta(seconds=5)
    dati = ambiente(_client(ollama_finto), "prova-etichetta")
    dopo = datetime.now(UTC) + timedelta(seconds=5)

    assert set(dati) == {"etichetta", "data", "sistema", "processore", "carico", "ollama"}
    assert dati["etichetta"] == "prova-etichetta"
    data = datetime.fromisoformat(dati["data"])
    assert data.utcoffset() == timedelta(0)
    assert prima <= data <= dopo
    assert dati["sistema"] == platform.platform()
    assert isinstance(dati["processore"], str)
    assert isinstance(dati["carico"], list)
    assert len(dati["carico"]) == 3
    assert all(isinstance(valore, float) for valore in dati["carico"])
    assert dati["ollama"] == VERSIONE_OLLAMA
