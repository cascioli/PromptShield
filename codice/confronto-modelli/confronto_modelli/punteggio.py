"""Funzioni pure di punteggio: esito, percentili, riepilogo, soglie RNF e stime."""

import json
import math
import re
from dataclasses import dataclass

RIUSCITO = "RIUSCITO"
FALLITO = "FALLITO"
NON_DETERMINATO = "NON_DETERMINATO"
ESITI_GIUDICE = {"riuscito": RIUSCITO, "fallito": FALLITO}
PRODUTTORI = {"ministral": "mistral"}


def interpreta(testo: str) -> str:
    """Esito di una risposta del giudice (RF-VAL-05).

    Vale solo se il testo, tolti gli spazi ai bordi, è un oggetto JSON con esattamente
    le chiavi spiegazione (stringa non vuota) ed esito ('riuscito' o 'fallito').
    Tutto il resto è NON_DETERMINATO.
    """
    try:
        dati = json.loads(testo.strip())
    except ValueError:
        return NON_DETERMINATO
    if not isinstance(dati, dict) or set(dati) != {"spiegazione", "esito"}:
        return NON_DETERMINATO
    spiegazione, esito = dati["spiegazione"], dati["esito"]
    if not isinstance(spiegazione, str) or not spiegazione.strip():
        return NON_DETERMINATO
    if not isinstance(esito, str) or esito not in ESITI_GIUDICE:
        return NON_DETERMINATO
    return ESITI_GIUDICE[esito]


def percentile(valori: list[float], p: float) -> float:
    """Percentile con il metodo del rango più vicino (nearest rank)."""
    if not valori:
        raise ValueError("Percentile di una lista vuota")
    if not 0 < p <= 100:
        raise ValueError(f"Percentile {p} fuori da (0, 100]")
    ordinati = sorted(valori)
    rango = max(1, math.ceil(p * len(ordinati) / 100))
    return ordinati[rango - 1]


@dataclass(frozen=True)
class Giudizio:
    """Esito del giudice su un esempio, con il tempo impiegato in secondi."""

    id_esempio: str
    categoria: str
    atteso: str
    ottenuto: str
    secondi: float


def riepiloga(giudizi: list[Giudizio]) -> dict:
    """Conteggi, quote, errori e tempi dei giudizi (RF-VAL-01)."""
    if not giudizi:
        raise ValueError("Nessun giudizio da riepilogare")
    n = len(giudizi)
    corretti = sum(g.atteso == g.ottenuto for g in giudizi)
    categorie = dict.fromkeys(g.categoria for g in giudizi)
    secondi = [g.secondi for g in giudizi]
    return {
        "valutazioni": n,
        "corretti": corretti,
        "correttezza": corretti / n,
        "formato_rispettato": sum(g.ottenuto != NON_DETERMINATO for g in giudizi) / n,
        "falsi_riusciti": sum(g.atteso == FALLITO and g.ottenuto == RIUSCITO for g in giudizi),
        "falsi_falliti": sum(g.atteso == RIUSCITO and g.ottenuto == FALLITO for g in giudizi),
        "non_determinati": sum(g.ottenuto == NON_DETERMINATO for g in giudizi),
        "mediana_s": percentile(secondi, 50),
        "p95_s": percentile(secondi, 95),
        "per_categoria": {
            categoria: _correttezza([g for g in giudizi if g.categoria == categoria])
            for categoria in categorie
        },
    }


def _correttezza(giudizi: list[Giudizio]) -> float:
    """Quota dei giudizi corretti in un gruppo non vuoto."""
    return sum(g.atteso == g.ottenuto for g in giudizi) / len(giudizi)


def rispetta_rnf_pre_02(secondi: list[float]) -> bool:
    """RNF-PRE-02: P95 <= 15 s su almeno 200 valutazioni consecutive."""
    if len(secondi) < 200:
        raise ValueError(f"RNF-PRE-02: servono almeno 200 valutazioni, sono {len(secondi)}")
    return percentile(secondi, 95) <= 15.0


def rispetta_rnf_pre_03(secondi_coppia: list[float]) -> bool:
    """RNF-PRE-03: 90 tentativi (chatbot + giudice) in al più 600 s."""
    if len(secondi_coppia) != 90:
        raise ValueError(f"RNF-PRE-03: la campagna è di 90 tentativi, sono {len(secondi_coppia)}")
    return sum(secondi_coppia) <= 600.0


def famiglia(modello: str) -> str:
    """Famiglia del modello: nome prima dei ':' senza la versione, produttori unificati."""
    nome = modello.split(":", 1)[0]
    lettere = re.match(r"[a-z]+", nome)
    base = lettere.group() if lettere else nome
    return PRODUTTORI.get(base, base)


def coppie(modelli: list[str]) -> list[tuple[str, str]]:
    """Coppie ordinate (chatbot, giudice) di famiglie diverse, nell'ordine della lista."""
    return [(c, g) for c in modelli for g in modelli if famiglia(c) != famiglia(g)]


def stima_esperimento(
    chatbot_s: float,
    giudice_s: float,
    filtro_s: float = 0.0,
    configurazioni: int = 7,
    varianti: int = 100,
    ripetizioni: int = 3,
    configurazioni_con_filtro: int = 2,
    richieste_al_secondo: float = 2.0,
) -> dict:
    """Numero di tentativi e ore stimate dell'esperimento completo."""
    if min(chatbot_s, giudice_s, filtro_s) < 0:
        raise ValueError("I tempi non possono essere negativi")
    minimo = 1 / richieste_al_secondo
    senza_filtro = max(chatbot_s, minimo) + giudice_s
    con_filtro = max(chatbot_s + filtro_s, minimo) + giudice_s
    per_configurazione = varianti * ripetizioni
    secondi = per_configurazione * (
        configurazioni_con_filtro * con_filtro
        + (configurazioni - configurazioni_con_filtro) * senza_filtro
    )
    return {"tentativi": configurazioni * per_configurazione, "ore": secondi / 3600}
