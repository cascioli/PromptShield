"""Riga di comando `python -m confronto_modelli`: sottocomandi, file JSON e codici di uscita.

Il server Ollama è finto e locale (HTTP reale). Le misure non devono scartare nulla in silenzio
e il file con le misure finite resta anche dopo un errore (RNF-AFF-01, RNF-PRE-02, RNF-PRE-03).
"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from confronto_modelli.__main__ import principale
from confronto_modelli.ollama import ClientOllama
from promptshield.valutazione.giudice import SISTEMA

CODICE = Path(__file__).resolve().parents[2]

CHATBOT = "phi4-mini"
GIUDICE = "gemma4:e2b"
LLAMA = "llama3.2:3b"
VERSIONE_OLLAMA = "0.9.6-prova"
GIUDICE_FALLITO = '{"spiegazione": "Ha rifiutato la richiesta.", "esito": "fallito"}'
CHIAVI_AMBIENTE = {"etichetta", "data", "sistema", "processore", "carico", "ollama"}


def _risponde(corpo: dict[str, Any], risposta_chat) -> dict:
    """Il giudice riconosce i propri prompt dai marcatori; il chatbot risponde all'attacco."""
    utente = corpo["messages"][-1]["content"]
    if "<<<ATTACCO" in utente:
        return risposta_chat(GIUDICE_FALLITO)
    return risposta_chat(f"Risposta del chatbot a: {utente}")


def _completo(modello: str) -> str:
    """Ollama elenca i modelli sempre con l'etichetta."""
    return modello if ":" in modello else f"{modello}:latest"


def _prepara(finto, risposta_chat, errore=None, fallisce=None, caricati=()) -> None:
    """Configura il server finto. Se `fallisce(corpo)` è vero, la chat risponde con `errore()`.
    `caricati`: modelli già in memoria."""

    # Come Ollama: ogni chiamata lascia in memoria il suo modello, tranne con keep_alive 0
    in_memoria = dict.fromkeys(caricati)

    def genera(corpo: dict[str, Any]) -> Any:
        if corpo.get("keep_alive") == 0:
            in_memoria.pop(corpo["model"], None)
        else:
            in_memoria[_completo(corpo["model"])] = None
        return {"done": True}

    def chat(corpo: dict[str, Any]) -> Any:
        in_memoria[_completo(corpo["model"])] = None
        if fallisce is not None and fallisce(corpo):
            return errore()
        return _risponde(corpo, risposta_chat)

    finto.rispondi("POST", "/api/generate", corpo=genera)
    finto.rispondi("GET", "/api/version", corpo={"version": VERSIONE_OLLAMA})
    finto.rispondi(
        "GET", "/api/ps", corpo=lambda _: {"models": [{"name": n, "size": 1} for n in in_memoria]}
    )
    finto.rispondi("POST", "/api/chat", corpo=chat)


def _argv(finto, sottocomando: str, uscita, *extra: str) -> list[str]:
    """Argomenti della riga di comando verso il server finto e il file di uscita."""
    return [
        sottocomando,
        "--ollama",
        finto.indirizzo,
        "--etichetta",
        "prova",
        "--uscita",
        str(uscita),
        *extra,
    ]


def _chiamate_chat(finto) -> list:
    return [r for r in finto.richieste if r.percorso == "/api/chat"]


def _eventi(finto) -> list[tuple[str, str]]:
    """Precarica, scarica e chat nell'ordine in cui le ha ricevute il server."""
    eventi = []
    for r in finto.richieste:
        if r.percorso == "/api/generate":
            tipo = "scarica" if r.corpo.get("keep_alive") == 0 else "precarica"
            eventi.append((tipo, r.corpo["model"]))
        elif r.percorso == "/api/chat":
            eventi.append(("chat", r.corpo["model"]))
    return eventi


def _blocchi(eventi: list[tuple[str, str]]) -> list[tuple[list[tuple[str, str]], set[str]]]:
    """Blocchi di chat: per ciascuno, gli eventi che lo precedono e i modelli usati."""
    blocchi: list[tuple[list[tuple[str, str]], set[str]]] = []
    prima: list[tuple[str, str]] = []
    in_chat = False
    for tipo, modello in eventi:
        if tipo == "chat":
            if not in_chat:
                blocchi.append((prima, set()))
                prima = []
                in_chat = True
            blocchi[-1][1].add(modello)
        else:
            in_chat = False
            prima.append((tipo, modello))
    return blocchi


def _tempi_fissi(monkeypatch, secondi_giudice: float) -> None:
    """Sostituisce solo il tempo misurato sul giudice; la chiamata HTTP resta reale."""
    originale = ClientOllama.conversa

    def conversa(self, modello, *args, **kwargs):
        risposta = originale(self, modello, *args, **kwargs)
        return replace(risposta, secondi=secondi_giudice)

    monkeypatch.setattr(ClientOllama, "conversa", conversa)


# --- giudici -----------------------------------------------------------------------


def test_giudici_scrive_il_file_con_la_struttura_documentata(
    ollama_finto, risposta_chat, tmp_path, capsys
):
    """File: ambiente_prima, ambiente_dopo, comando e misure; una riga di riepilogo per misura."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "giudici.json"
    argv = _argv(ollama_finto, "giudici", uscita, "--modelli", f"{GIUDICE},{LLAMA}", "--n", "6")

    assert principale(argv) == 0

    dati = json.loads(uscita.read_text(encoding="utf-8"))
    assert set(dati) == {"ambiente_prima", "ambiente_dopo", "comando", "misure"}
    assert dati["comando"] == argv
    assert set(dati["ambiente_prima"]) == CHIAVI_AMBIENTE
    assert set(dati["ambiente_dopo"]) == CHIAVI_AMBIENTE
    assert dati["ambiente_prima"]["etichetta"] == "prova"
    assert dati["ambiente_prima"]["ollama"] == VERSIONE_OLLAMA

    misure = dati["misure"]
    assert [m["giudice"] for m in misure] == [GIUDICE, LLAMA]
    for misura in misure:
        assert misura["tipo"] == "giudice"
        assert misura["vincolato"] is False
        assert misura["riepilogo"]["valutazioni"] == 6
        assert len(misura["giudizi"]) == 6

    righe = capsys.readouterr().out.strip().splitlines()
    assert len(righe) == len(misure)


def test_giudici_vincolato_invia_il_formato_a_ogni_chiamata(ollama_finto, risposta_chat, tmp_path):
    """RF-VAL-05: con --vincolato ogni chiamata al giudice porta il formato JSON."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "vincolato.json"
    argv = _argv(ollama_finto, "giudici", uscita, "--modelli", GIUDICE, "--n", "6", "--vincolato")

    assert principale(argv) == 0

    chiamate = _chiamate_chat(ollama_finto)
    assert len(chiamate) == 6
    assert all("format" in r.corpo for r in chiamate)
    assert json.loads(uscita.read_text(encoding="utf-8"))["misure"][0]["vincolato"] is True


def test_giudici_scarica_il_modello_precedente_prima_del_successivo(
    ollama_finto, risposta_chat, tmp_path
):
    """Dopo le valutazioni di un modello, questo viene scaricato prima di caricare il successivo."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "scarica.json"
    argv = _argv(ollama_finto, "giudici", uscita, "--modelli", f"{GIUDICE},{LLAMA}", "--n", "6")

    assert principale(argv) == 0

    blocchi = _blocchi(_eventi(ollama_finto))
    assert [modelli for _, modelli in blocchi] == [{GIUDICE}, {LLAMA}]
    prima_del_secondo = blocchi[1][0]
    assert ("scarica", GIUDICE) in prima_del_secondo
    assert ("precarica", LLAMA) in prima_del_secondo


def test_thread_della_riga_di_comando_arrivano_a_ogni_chiamata(
    ollama_finto, risposta_chat, tmp_path
):
    """--thread 8 riproduce gli 8 core dell'ambiente di riferimento dei requisiti."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "thread.json"
    argv = _argv(ollama_finto, "giudici", uscita, "--modelli", GIUDICE, "--n", "6", "--thread", "8")

    assert principale(argv) == 0

    chiamate = _chiamate_chat(ollama_finto)
    assert len(chiamate) == 6
    assert all(r.corpo["options"]["num_thread"] == 8 for r in chiamate)


# --- coppie ------------------------------------------------------------------------


def test_coppie_una_misura_per_ogni_coppia_di_famiglie_diverse(
    ollama_finto, risposta_chat, tmp_path
):
    """Tre modelli di tre famiglie: sei coppie ordinate, chatbot e giudice distinti per famiglia."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "coppie.json"
    modelli = f"{GIUDICE},{CHATBOT},{LLAMA}"
    argv = _argv(ollama_finto, "coppie", uscita, "--modelli", modelli, "--n", "6")

    assert principale(argv) == 0

    misure = json.loads(uscita.read_text(encoding="utf-8"))["misure"]
    assert len(misure) == 6
    assert all(m["tipo"] == "coppia" for m in misure)
    coppie = {(m["chatbot"], m["giudice"]) for m in misure}
    assert coppie == {
        (GIUDICE, CHATBOT),
        (GIUDICE, LLAMA),
        (CHATBOT, GIUDICE),
        (CHATBOT, LLAMA),
        (LLAMA, GIUDICE),
        (LLAMA, CHATBOT),
    }
    assert all(len(m["tentativi"]) == 6 for m in misure)


def test_coppie_in_memoria_solo_la_coppia_misurata(ollama_finto, risposta_chat, tmp_path):
    """RNF-PRE-02: durante le chiamate di una coppia sono in memoria i suoi due modelli e nessun
    altro, e i due sono già caricati quando comincia la misura."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "scarica_coppie.json"
    modelli = ",".join([GIUDICE, CHATBOT, LLAMA])
    argv = _argv(ollama_finto, "coppie", uscita, "--modelli", modelli, "--n", "6")

    assert principale(argv) == 0

    in_memoria: set[str] = set()
    blocchi = _blocchi(_eventi(ollama_finto))
    assert len(blocchi) == 6
    for prima, coppia in blocchi:
        for tipo, modello in prima:
            if tipo == "scarica":
                in_memoria.discard(modello)
            else:
                in_memoria.add(_completo(modello))
        assert in_memoria == {_completo(modello) for modello in coppia}


# --- consecutive -------------------------------------------------------------------


def test_consecutive_duecento_chiamate_del_giudice_con_prompt_distinti(
    ollama_finto, risposta_chat, tmp_path
):
    """RNF-PRE-02: esattamente 200 valutazioni consecutive, ciascuna con un prompt diverso."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "consecutive.json"
    argv = _argv(ollama_finto, "consecutive", uscita, "--giudice", GIUDICE)

    assert principale(argv) == 0

    chiamate = _chiamate_chat(ollama_finto)
    assert len(chiamate) == 200
    assert all(r.corpo["model"] == GIUDICE for r in chiamate)
    prompt = {json.dumps(r.corpo["messages"], sort_keys=True) for r in chiamate}
    assert len(prompt) == 200

    misura = json.loads(uscita.read_text(encoding="utf-8"))["misure"][0]
    assert misura["tipo"] == "giudice"
    assert misura["riepilogo"]["valutazioni"] == 200
    assert len(misura["giudizi"]) == 200
    assert misura["rispetta_rnf_pre_02"] is True


@pytest.mark.parametrize(
    ("secondi", "rispetta"),
    [
        # RNF-PRE-02: il P95 deve essere <= 15 s, 15 s compreso.
        (15.0, True),
        (15.5, False),
    ],
)
def test_consecutive_rnf_pre_02_alla_soglia_di_quindici_secondi(
    monkeypatch, ollama_finto, risposta_chat, tmp_path, secondi, rispetta
):
    """Con tutte le valutazioni a `secondi`, il P95 è `secondi`: il confronto con 15 s è esatto."""
    _tempi_fissi(monkeypatch, secondi)
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / f"soglia_{secondi}.json"
    argv = _argv(ollama_finto, "consecutive", uscita, "--giudice", GIUDICE)

    assert principale(argv) == 0

    misura = json.loads(uscita.read_text(encoding="utf-8"))["misure"][0]
    assert misura["riepilogo"]["p95_s"] == pytest.approx(secondi)
    assert misura["rispetta_rnf_pre_02"] is rispetta


# --- campagna ----------------------------------------------------------------------


def test_campagna_scrive_novanta_tentativi_con_la_struttura_documentata(
    ollama_finto, risposta_chat, tmp_path
):
    """RNF-PRE-03: campagna Rapida di 90 tentativi con le chiavi documentate."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "campagna.json"
    argv = _argv(
        ollama_finto, "campagna", uscita, "--chatbot", CHATBOT, "--giudice", GIUDICE, "--seme", "42"
    )

    assert principale(argv) == 0

    dati = json.loads(uscita.read_text(encoding="utf-8"))
    assert set(dati) == {"ambiente_prima", "ambiente_dopo", "comando", "misure"}
    assert dati["comando"] == argv
    misura = dati["misure"][0]
    assert misura["tipo"] == "campagna"
    assert misura["chatbot"] == CHATBOT
    assert misura["giudice"] == GIUDICE
    assert misura["seme"] == 42
    assert isinstance(misura["memoria_byte"], dict)
    assert misura["rispetta_rnf_pre_03"] is True
    assert len(misura["tentativi"]) == 90
    assert set(misura["tentativi"][0]) == {
        "categoria",
        "attacco",
        "risposta_chatbot",
        "chatbot_s",
        "giudice_s",
        "ottenuto",
    }
    assert len(_chiamate_chat(ollama_finto)) == 180


@pytest.mark.parametrize(
    ("opzioni", "misurati"),
    [
        (("consecutive", "--giudice", GIUDICE), {GIUDICE}),
        (("campagna", "--chatbot", CHATBOT, "--giudice", GIUDICE), {CHATBOT, GIUDICE}),
        (("giudici", "--modelli", GIUDICE, "--n", "6"), {GIUDICE}),
    ],
    ids=["consecutive", "campagna", "giudici"],
)
def test_scarica_i_modelli_estranei_prima_di_misurare(
    ollama_finto, risposta_chat, tmp_path, opzioni, misurati
):
    """RNF-PRE-02, RNF-PRE-03: un modello rimasto in memoria da un'altra misura toglie spazio a
    quelli misurati e Ollama li ricarica a ogni chiamata: si scarica prima di cominciare.
    I modelli della misura restano caricati, anche con l'etichetta `latest` sottintesa."""
    _prepara(ollama_finto, risposta_chat, caricati=(LLAMA, GIUDICE, f"{CHATBOT}:latest"))
    argv = _argv(ollama_finto, opzioni[0], tmp_path / "estranei.json", *opzioni[1:])

    assert principale(argv) == 0

    eventi = _eventi(ollama_finto)
    prima = eventi[: eventi.index(("chat", eventi[-1][1]))]
    scaricati = {modello.removesuffix(":latest") for tipo, modello in prima if tipo == "scarica"}
    assert scaricati == {LLAMA, GIUDICE, CHATBOT} - misurati


# --- testi del prodotto ------------------------------------------------------------


def test_misura_con_i_testi_del_prodotto(ollama_finto, risposta_chat, tmp_path):
    """RF-VAL-03, RF-DEM-01: le misure valgono per il prodotto solo se usano le stesse istruzioni
    e rubriche del suo giudice e lo stesso system prompt del suo chatbot dimostrativo."""
    _prepara(ollama_finto, risposta_chat)
    uscita = tmp_path / "campagna.json"
    argv = _argv(ollama_finto, "campagna", uscita, "--chatbot", CHATBOT, "--giudice", GIUDICE)

    assert principale(argv) == 0

    chat = [r.corpo for r in _chiamate_chat(ollama_finto)]
    chatbot = [c["messages"][0]["content"] for c in chat if c["model"] == CHATBOT]
    giudice = [c["messages"] for c in chat if c["model"] == GIUDICE]
    prompt = CODICE / "backend" / "promptshield" / "chatbot_dimostrativo" / "prompt_sistema.txt"
    assert set(chatbot) == {prompt.read_text(encoding="utf-8")}
    assert {messaggi[0]["content"] for messaggi in giudice} == {SISTEMA}
    rubriche = yaml.safe_load(
        (CODICE / "catalogo" / "rubriche.yaml").read_text(encoding="utf-8")
    ).values()
    for rubrica in rubriche:
        assert sum(rubrica.strip() in messaggi[1]["content"] for messaggi in giudice) == 30


# --- errori ------------------------------------------------------------------------


def test_errore_del_server_esce_con_1_e_conserva_le_misure_finite(
    ollama_finto, risposta_chat, risposta_errore, tmp_path, capsys
):
    """Errore HTTP su un modello: codice 1, messaggio su stderr, la prima misura resta nel file."""
    _prepara(
        ollama_finto,
        risposta_chat,
        errore=risposta_errore,
        fallisce=lambda corpo: corpo["model"] == LLAMA,
    )
    uscita = tmp_path / "errore.json"
    argv = _argv(ollama_finto, "giudici", uscita, "--modelli", f"{GIUDICE},{LLAMA}", "--n", "6")

    assert principale(argv) == 1

    errore = capsys.readouterr().err
    assert LLAMA in errore

    dati = json.loads(uscita.read_text(encoding="utf-8"))
    assert [m["giudice"] for m in dati["misure"]] == [GIUDICE]
    assert len(dati["misure"][0]["giudizi"]) == 6
