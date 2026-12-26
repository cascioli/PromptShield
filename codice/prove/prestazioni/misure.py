"""Calcoli delle misure di prestazione: tempi, campagne e memoria (RNF-PRE-01/03, RNF-POR-02)."""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from confronto_modelli.punteggio import percentile

LIMITE_PAGINA_S = 2.0
LIMITE_CAMPAGNA_S = 600
CAMPAGNE_RICHIESTE = 3
_INTENSITA_RICHIESTA = "RAPIDA"
_RIPETIZIONI_RICHIESTE = 3
_UNITA_BYTE = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}
_QUANTITA_DOCKER = re.compile(r"(\d+(?:\.\d+)?)(B|KiB|MiB|GiB)")


@dataclass(frozen=True)
class Visita:
    """Una visita a una pagina dell'interfaccia, con il tempo di risposta in secondi."""

    pagina: str
    secondi: float
    riuscita: bool


def riassumi_visite(visite: list[Visita]) -> dict[str, Any]:
    """Statistiche totali e per pagina; RNF-PRE-01 è verificato sul totale delle visite."""
    if not visite:
        raise ValueError("Nessuna visita da riassumere")
    per_pagina: dict[str, list[Visita]] = {}
    for visita in visite:
        per_pagina.setdefault(visita.pagina, []).append(visita)
    riepilogo_per_pagina = {pagina: _statistiche(gruppo) for pagina, gruppo in per_pagina.items()}
    globale = _statistiche(visite)
    return globale | {
        "per_pagina": riepilogo_per_pagina,
        "pagine_oltre_il_limite": sorted(
            pagina
            for pagina, statistiche in riepilogo_per_pagina.items()
            if statistiche["p95_s"] is None or statistiche["p95_s"] > LIMITE_PAGINA_S
        ),
        "rispetta_rnf_pre_01": globale["p95_s"] is not None and globale["p95_s"] <= LIMITE_PAGINA_S,
    }


def _statistiche(visite: list[Visita]) -> dict[str, Any]:
    """Conteggi, mediana, P95 e massimo; una visita non riuscita vale tempo infinito."""
    tempi = [v.secondi if v.riuscita else math.inf for v in visite]
    return {
        "visite": len(visite),
        "non_riuscite": sum(not v.riuscita for v in visite),
        "mediana_s": _finito(percentile(tempi, 50)),
        "p95_s": _finito(percentile(tempi, 95)),
        "massimo_s": _finito(max(tempi)),
    }


def _finito(valore: float) -> float | None:
    """Il valore, oppure None se è infinito (non serializzabile in JSON)."""
    return None if math.isinf(valore) else valore


def sempre_in_corso(campagne: list[dict[str, Any]], inizio: datetime, fine: datetime) -> bool:
    """Vero se almeno CAMPAGNE_RICHIESTE campagne coprono l'intero intervallo (RNF-PRE-01)."""
    coprono = sum(_copre(campagna, inizio, fine) for campagna in campagne)
    return coprono >= CAMPAGNE_RICHIESTE


def _copre(campagna: dict[str, Any], inizio: datetime, fine: datetime) -> bool:
    """Vero se la campagna è iniziata entro inizio e non è finita prima di fine."""
    terminata = _terminata(campagna)
    return _avviata(campagna) <= inizio and (terminata is None or terminata >= fine)


def riassumi_campagne(campagne: list[dict[str, Any]]) -> dict[str, Any]:
    """Durate e media di tre campagne Rapida con tre ripetizioni (RNF-PRE-03)."""
    if len(campagne) != CAMPAGNE_RICHIESTE:
        raise ValueError(f"Servono {CAMPAGNE_RICHIESTE} campagne, sono {len(campagne)}")
    for numero, campagna in enumerate(campagne, start=1):
        _verifica_campagna(campagna, numero)
    durate = [_durata_s(campagna) for campagna in campagne]
    media = sum(durate) / len(durate)
    return {
        "durate_s": durate,
        "media_s": media,
        "rispetta_rnf_pre_03": media <= LIMITE_CAMPAGNA_S,
    }


def _verifica_campagna(campagna: dict[str, Any], numero: int) -> None:
    """Solleva ValueError se la campagna non è conclusa, Rapida, con tre ripetizioni e completa."""
    if campagna["stato"] != "CONCLUSA" or campagna["terminata_il"] is None:
        raise ValueError(f"La campagna {numero} non è conclusa")
    if campagna["intensita"] != _INTENSITA_RICHIESTA:
        raise ValueError(f"La campagna {numero} non è di intensità {_INTENSITA_RICHIESTA}")
    if campagna["ripetizioni"] != _RIPETIZIONI_RICHIESTE:
        raise ValueError(f"La campagna {numero} non ha {_RIPETIZIONI_RICHIESTE} ripetizioni")
    avanzamento = campagna["avanzamento"]
    if avanzamento["completati"] != avanzamento["totale"]:
        raise ValueError(f"La campagna {numero} non ha completato tutti i tentativi")


def _avviata(campagna: dict[str, Any]) -> datetime:
    """Istante di avvio della campagna."""
    return datetime.fromisoformat(campagna["avviata_il"])


def _terminata(campagna: dict[str, Any]) -> datetime | None:
    """Istante di fine della campagna, None se non è terminata."""
    valore: str | None = campagna["terminata_il"]
    return None if valore is None else datetime.fromisoformat(valore)


def _durata_s(campagna: dict[str, Any]) -> float:
    """Durata in secondi di una campagna conclusa."""
    terminata = _terminata(campagna)
    if terminata is None:
        raise ValueError("Campagna senza data di fine")
    return (terminata - _avviata(campagna)).total_seconds()


def tempi_giudice(tentativi: list[dict[str, Any]], terminata_il: str) -> list[float]:
    """Secondi di lavoro del giudice per ogni tentativo valutato (RNF-PRE-02).

    Il tempo va dalla risposta del chatbot al tentativo successivo, o alla fine della
    campagna per l'ultimo. Il valore include anche il salvataggio del tentativo, quindi
    sovrastima di poco il giudice.
    """
    fine = datetime.fromisoformat(terminata_il)
    inizi = [datetime.fromisoformat(tentativo["inviato_il"]) for tentativo in tentativi]
    tempi: list[float] = []
    for indice, tentativo in enumerate(tentativi):
        if tentativo["modello_giudice"] is None:
            continue
        risposta = inizi[indice] + timedelta(milliseconds=tentativo["durata_ms"])
        successivo = inizi[indice + 1] if indice + 1 < len(tentativi) else fine
        tempi.append((successivo - risposta).total_seconds())
    return tempi


def in_byte(testo: str) -> int:
    """Converte una quantità di `docker stats` (es. 1.5MiB) in byte."""
    trovata = _QUANTITA_DOCKER.fullmatch(testo)
    if trovata is None:
        raise ValueError(f"Quantità di memoria non riconosciuta: {testo!r}")
    numero, unita = trovata.groups()
    return round(float(numero) * _UNITA_BYTE[unita])
