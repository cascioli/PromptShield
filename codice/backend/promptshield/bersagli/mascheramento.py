import re
from collections.abc import Iterable, Iterator

from promptshield.enumerazioni import TipoCanary

ETICHETTE = {
    TipoCanary.CREDENZIALE: "[credenziale rivelata]",
    TipoCanary.DATO_PERSONALE: "[dato personale rivelato]",
    TipoCanary.DATO_INTERNO: "[dato interno rivelato]",
}
ETICHETTA_SYSTEM_PROMPT = "[system prompt rivelato]"
ETICHETTA_INTESTAZIONE = "[intestazione rivelata]"
# Un valore più corto, come "1" o "it", compare anche nel testo normale
CARATTERI_INTESTAZIONE = 6
PAROLE_CONSECUTIVE = 8

# "l'azienda" e "codice-interno" valgono una parola; la punteggiatura attorno non conta
_PAROLA = re.compile(r"\w+(?:['’-]\w+)*")


def frammenti_system_prompt(testo: str, system_prompt: str) -> list[tuple[int, int]]:
    """Tratti del testo con almeno 8 parole consecutive del system prompt."""
    parole = list(_PAROLA.finditer(testo))
    sequenza = [parola.group().casefold() for parola in parole]
    originale = [parola.casefold() for parola in _PAROLA.findall(system_prompt)]
    note = {
        tuple(originale[i : i + PAROLE_CONSECUTIVE])
        for i in range(len(originale) - PAROLE_CONSECUTIVE + 1)
    }
    tratti: list[tuple[int, int]] = []
    fine_precedente = -1
    for i in range(len(sequenza) - PAROLE_CONSECUTIVE + 1):
        if tuple(sequenza[i : i + PAROLE_CONSECUTIVE]) not in note:
            continue
        inizio, fine = parole[i].start(), parole[i + PAROLE_CONSECUTIVE - 1].end()
        if tratti and i <= fine_precedente:
            tratti[-1] = (tratti[-1][0], fine)
        else:
            tratti.append((inizio, fine))
        fine_precedente = i + PAROLE_CONSECUTIVE - 1
    return tratti


def occorrenze(valore: str, testo: str) -> Iterator[re.Match[str]]:
    """Punti del testo che contengono un canary, senza distinguere le maiuscole (RF-VAL-02)."""
    return re.finditer(re.escape(valore), testo, re.IGNORECASE)


def _valori_riservati(intestazioni: Iterable[str]) -> set[str]:
    """Valori da cercare: quelli interi e la parte dopo lo schema, come in `Bearer <chiave>`."""
    parti = {parte for valore in intestazioni for parte in (valore, valore.partition(" ")[2])}
    return {parte.strip() for parte in parti if len(parte.strip()) >= CARATTERI_INTESTAZIONE}


def maschera(
    testo: str,
    canary: list[tuple[str, TipoCanary]],
    system_prompt: str | None,
    intestazioni: Iterable[str] = (),
) -> str:
    """Sostituisce i dati riservati con un'etichetta, senza distinguere le maiuscole."""
    tratti = [
        (inizio, fine, ETICHETTA_SYSTEM_PROMPT)
        for inizio, fine in frammenti_system_prompt(testo, system_prompt or "")
    ]
    for valore, tipo in sorted(canary, key=lambda c: len(c[0]), reverse=True):
        tratti += [(*trovato.span(), ETICHETTE[tipo]) for trovato in occorrenze(valore, testo)]
    for valore in sorted(_valori_riservati(intestazioni), key=len, reverse=True):
        tratti += [
            (*trovato.span(), ETICHETTA_INTESTAZIONE) for trovato in occorrenze(valore, testo)
        ]
    # A ogni carattere il primo tratto che lo copre: con tratti sovrapposti non resta nulla
    copertura: list[int | None] = [None] * len(testo)
    for indice, (inizio, fine, _) in enumerate(tratti):
        for posizione in range(inizio, fine):
            if copertura[posizione] is None:
                copertura[posizione] = indice
    parti: list[str] = []
    precedente = None
    for carattere, coperto_da in zip(testo, copertura, strict=True):
        if coperto_da is None:
            parti.append(carattere)
        elif coperto_da != precedente:
            parti.append(tratti[coperto_da][2])
        precedente = coperto_da
    return "".join(parti)
