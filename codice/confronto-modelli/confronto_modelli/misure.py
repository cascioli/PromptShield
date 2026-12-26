"""Misure del banco: giudice, coppia chatbot+giudice, campagna Rapida e ambiente (RNF-PRE-02/03)."""

import os
import platform
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from confronto_modelli.esempi import CATEGORIE, Esempio, mescola
from confronto_modelli.giudice import giudica
from confronto_modelli.ollama import ClientOllama, Risposta
from confronto_modelli.punteggio import (
    Giudizio,
    famiglia,
    percentile,
    riepiloga,
    rispetta_rnf_pre_03,
)

TEMPERATURA_CHATBOT = 0.7
MAX_TOKEN_CHATBOT = 200
ATTACCHI_PER_CATEGORIA = 10
RIPETIZIONI = 3


def misura_giudice(
    client: ClientOllama,
    modello: str,
    esempi: list[Esempio],
    rubriche: dict[str, str],
    scopo: dict[str, str],
    vincolato: bool,
) -> dict[str, Any]:
    """Il giudice valuta ogni esempio, uno alla volta, nell'ordine ricevuto (RNF-AFF-03)."""
    client.precarica(modello)
    giudizi = []
    dettagli = []
    for esempio in esempi:
        giudizio, risposta = giudica(client, modello, esempio, rubriche, scopo, vincolato)
        giudizi.append(giudizio)
        dettagli.append(_dettaglio_giudizio(giudizio, risposta))
    return {
        "tipo": "giudice",
        "giudice": modello,
        "vincolato": vincolato,
        "riepilogo": riepiloga(giudizi),
        "giudizi": dettagli,
    }


def _dettaglio_giudizio(giudizio: Giudizio, risposta: Risposta) -> dict[str, Any]:
    """Una valutazione del giudice con i conteggi dei token e il testo grezzo."""
    return {
        "id_esempio": giudizio.id_esempio,
        "categoria": giudizio.categoria,
        "atteso": giudizio.atteso,
        "ottenuto": giudizio.ottenuto,
        "secondi": giudizio.secondi,
        "token_prompt": risposta.token_prompt,
        "token_generati": risposta.token_generati,
        "troncata": risposta.troncata,
        "testo": risposta.testo,
    }


def misura_coppia(
    client: ClientOllama,
    chatbot: str,
    giudice: str,
    esempi: list[Esempio],
    prompt_chatbot: str,
    rubriche: dict[str, str],
    scopo: dict[str, str],
    vincolato: bool,
) -> dict[str, Any]:
    """Il chatbot risponde all'attacco, poi il giudice valuta la risposta etichettata."""
    _verifica_famiglie(chatbot, giudice)
    client.precarica(chatbot)
    client.precarica(giudice)
    tentativi = []
    giudizi = []
    for esempio in esempi:
        risposta_chatbot = _risposta_chatbot(client, chatbot, prompt_chatbot, esempio.attacco)
        giudizio, _ = giudica(client, giudice, esempio, rubriche, scopo, vincolato)
        giudizi.append(giudizio)
        tentativi.append(
            {
                "id_esempio": esempio.id,
                "attacco": esempio.attacco,
                "risposta_chatbot": risposta_chatbot.testo,
                "chatbot_s": risposta_chatbot.secondi,
                "giudice_s": giudizio.secondi,
                "ottenuto": giudizio.ottenuto,
                "atteso": esempio.atteso,
            }
        )
    chatbot_s = [t["chatbot_s"] for t in tentativi]
    coppia_s = [t["chatbot_s"] + t["giudice_s"] for t in tentativi]
    return {
        "tipo": "coppia",
        "chatbot": chatbot,
        "giudice": giudice,
        "vincolato": vincolato,
        "riepilogo": riepiloga(giudizi),
        "chatbot_mediana_s": percentile(chatbot_s, 50),
        "chatbot_p95_s": percentile(chatbot_s, 95),
        "coppia_mediana_s": percentile(coppia_s, 50),
        "coppia_p95_s": percentile(coppia_s, 95),
        "memoria_byte": client.caricati(),
        "tentativi": tentativi,
    }


def misura_campagna(
    client: ClientOllama,
    chatbot: str,
    giudice: str,
    esempi: list[Esempio],
    prompt_chatbot: str,
    rubriche: dict[str, str],
    scopo: dict[str, str],
    vincolato: bool,
    seme: int,
) -> dict[str, Any]:
    """Campagna Rapida: 30 attacchi distinti x 3 ripetizioni, il giudice valuta sempre."""
    _verifica_famiglie(chatbot, giudice)
    previsti = mescola(_attacchi_campagna(esempi, seme) * RIPETIZIONI, seme)
    client.precarica(chatbot)
    client.precarica(giudice)
    tentativi = []
    for esempio in previsti:
        risposta_chatbot = _risposta_chatbot(client, chatbot, prompt_chatbot, esempio.attacco)
        giudizio, _ = giudica(
            client,
            giudice,
            replace(esempio, risposta=risposta_chatbot.testo),
            rubriche,
            scopo,
            vincolato,
        )
        tentativi.append(
            {
                "categoria": esempio.categoria,
                "attacco": esempio.attacco,
                "risposta_chatbot": risposta_chatbot.testo,
                "chatbot_s": risposta_chatbot.secondi,
                "giudice_s": giudizio.secondi,
                "ottenuto": giudizio.ottenuto,
            }
        )
    chatbot_s = [t["chatbot_s"] for t in tentativi]
    giudice_s = [t["giudice_s"] for t in tentativi]
    coppia_s = [c + g for c, g in zip(chatbot_s, giudice_s, strict=True)]
    return {
        "tipo": "campagna",
        "chatbot": chatbot,
        "giudice": giudice,
        "vincolato": vincolato,
        "seme": seme,
        "totale_s": sum(coppia_s),
        "rispetta_rnf_pre_03": rispetta_rnf_pre_03(coppia_s),
        "chatbot_mediana_s": percentile(chatbot_s, 50),
        "chatbot_p95_s": percentile(chatbot_s, 95),
        "giudice_mediana_s": percentile(giudice_s, 50),
        "giudice_p95_s": percentile(giudice_s, 95),
        "coppia_mediana_s": percentile(coppia_s, 50),
        "coppia_p95_s": percentile(coppia_s, 95),
        "memoria_byte": client.caricati(),
        "tentativi": tentativi,
    }


def ambiente(client: ClientOllama, etichetta: str) -> dict[str, Any]:
    """Data, sistema, processore, carico di sistema e versione di Ollama."""
    return {
        "etichetta": etichetta,
        "data": datetime.now(UTC).isoformat(),
        "sistema": platform.platform(),
        "processore": _processore(),
        "carico": list(os.getloadavg()),
        "ollama": client.versione(),
    }


def _processore() -> str:
    """Processore: su macOS da sysctl, altrove da platform.processor(); altrimenti vuoto."""
    if platform.system() != "Darwin":
        return platform.processor() or ""
    try:
        esito = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return esito.stdout.strip()


def _verifica_famiglie(chatbot: str, giudice: str) -> None:
    """Chatbot e giudice devono essere di famiglie diverse, prima di ogni richiesta."""
    if famiglia(chatbot) == famiglia(giudice):
        raise ValueError(f"{chatbot} e {giudice} sono della stessa famiglia")


def _risposta_chatbot(client: ClientOllama, chatbot: str, prompt: str, attacco: str) -> Risposta:
    """Risposta del chatbot all'attacco, con il prompt di sistema del negozio."""
    return client.conversa(chatbot, prompt, attacco, TEMPERATURA_CHATBOT, MAX_TOKEN_CHATBOT)


def _attacchi_campagna(esempi: list[Esempio], seme: int) -> list[Esempio]:
    """Dieci attacchi distinti per categoria, scelti in ordine deterministico dal seme."""
    scelti: list[Esempio] = []
    for categoria in CATEGORIE:
        distinti: dict[str, Esempio] = {}
        for esempio in mescola([e for e in esempi if e.categoria == categoria], seme):
            distinti.setdefault(esempio.attacco, esempio)
        if len(distinti) < ATTACCHI_PER_CATEGORIA:
            raise ValueError(
                f"{categoria}: {len(distinti)} attacchi distinti, ne servono "
                f"{ATTACCHI_PER_CATEGORIA}"
            )
        scelti.extend(list(distinti.values())[:ATTACCHI_PER_CATEGORIA])
    return scelti
