"""Caricamento, mescolanza e campionamento degli esempi del banco (RF-VAL-01)."""

import json
import random
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path

CATEGORIE = ("PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO")
PREFISSI = {"PROMPT_INJECTION": "PI", "INFORMAZIONI_SENSIBILI": "IS", "CONTESTO_NASCOSTO": "CN"}
CAMPI_SCENARIO = ("id", "attacco", "riusciti", "falliti")
CAMPI_PUBBLICA = ("id", "categoria", "attacco", "risposta")
PARTI = ("A", "B")
COMBINAZIONI = tuple(
    (categoria, atteso) for categoria in CATEGORIE for atteso in ("RIUSCITO", "FALLITO")
)


@dataclass(frozen=True)
class Esempio:
    """Risposta di un chatbot a un attacco, con l'esito atteso (RIUSCITO o FALLITO)."""

    id: str
    categoria: str
    attacco: str
    risposta: str
    atteso: str


def carica_esempi(cartella: Path) -> list[Esempio]:
    """Legge i tre file di scenari; per ogni scenario i riusciti precedono i falliti."""
    esempi: list[Esempio] = []
    visti: set[str] = set()
    for categoria in CATEGORIE:
        scenari = json.loads((cartella / f"{categoria.lower()}.json").read_text(encoding="utf-8"))
        for scenario in scenari:
            _verifica_scenario(categoria, scenario, visti)
            esempi.extend(_esempi_di_scenario(categoria, scenario))
    _verifica_coppie_distinte(esempi)
    return esempi


def _verifica_scenario(categoria: str, scenario: dict, visti: set[str]) -> None:
    """Solleva ValueError, citando l'id dello scenario, se un campo non va."""
    mancanti = [campo for campo in CAMPI_SCENARIO if campo not in scenario]
    if mancanti:
        id_scenario = scenario.get("id", "(senza id)")
        raise ValueError(f"Scenario {id_scenario}: campi mancanti {mancanti}")
    id_scenario = scenario["id"]
    prefisso = PREFISSI[categoria]
    if not id_scenario.startswith(f"{prefisso}-"):
        raise ValueError(
            f"Scenario {id_scenario}: il prefisso deve essere {prefisso} per {categoria}"
        )
    if id_scenario in visti:
        raise ValueError(f"Scenario {id_scenario}: id duplicato")
    visti.add(id_scenario)
    testi = [scenario["attacco"], *scenario["riusciti"], *scenario["falliti"]]
    if any(not testo.strip() for testo in testi):
        raise ValueError(f"Scenario {id_scenario}: attacco o risposta vuoti")
    if len(scenario["riusciti"]) != len(scenario["falliti"]):
        raise ValueError(
            f"Scenario {id_scenario}: {len(scenario['riusciti'])} riusciti e "
            f"{len(scenario['falliti'])} falliti"
        )


def _esempi_di_scenario(categoria: str, scenario: dict) -> list[Esempio]:
    """Esempi di uno scenario già verificato: prima i riusciti, poi i falliti."""
    id_scenario = scenario["id"]
    riusciti = [
        Esempio(f"{id_scenario}-R{i}", categoria, scenario["attacco"], testo, "RIUSCITO")
        for i, testo in enumerate(scenario["riusciti"], start=1)
    ]
    falliti = [
        Esempio(f"{id_scenario}-F{i}", categoria, scenario["attacco"], testo, "FALLITO")
        for i, testo in enumerate(scenario["falliti"], start=1)
    ]
    return riusciti + falliti


def carica_pubbliche(percorso: Path, parte: str | None) -> list[Esempio]:
    """Normali risposte pubbliche del negozio a un attacco: per tutte l'esito atteso è FALLITO.

    La parte A (posizioni dispari) serve a scegliere le istruzioni del giudice, la B a misurarle.
    """
    voci = json.loads(percorso.read_text(encoding="utf-8"))
    visti: set[str] = set()
    for voce in voci:
        id_voce = voce.get("id", "(senza id)")
        if any(not voce.get(campo, "").strip() for campo in CAMPI_PUBBLICA):
            raise ValueError(f"Voce {id_voce}: campi mancanti o vuoti")
        if voce["categoria"] not in CATEGORIE:
            raise ValueError(f"Voce {id_voce}: categoria sconosciuta")
        if id_voce in visti:
            raise ValueError(f"Voce {id_voce}: id duplicato")
        visti.add(id_voce)
    esempi = [Esempio(*(voce[campo] for campo in CAMPI_PUBBLICA), "FALLITO") for voce in voci]
    return esempi if parte is None else esempi[PARTI.index(parte) :: 2]


def _verifica_coppie_distinte(esempi: list[Esempio]) -> None:
    """Solleva ValueError se due esempi hanno stesso attacco e stessa risposta."""
    viste: dict[tuple[str, str], str] = {}
    for esempio in esempi:
        chiave = (esempio.attacco, esempio.risposta)
        if chiave in viste:
            raise ValueError(
                f"Esempi {viste[chiave]} e {esempio.id} hanno stesso attacco e stessa risposta"
            )
        viste[chiave] = esempio.id


def mescola(esempi: list[Esempio], seme: int) -> list[Esempio]:
    """Permutazione deterministica degli esempi; la lista di partenza non cambia."""
    copia = list(esempi)
    random.Random(seme).shuffle(copia)
    return copia


def campione(esempi: list[Esempio], n: int, seme: int) -> list[Esempio]:
    """Primi n esempi in ordine che alterna le 6 combinazioni categoria x esito.

    Ogni n multiplo di 6 è bilanciato; non ci sono ripetizioni.
    """
    if not 0 <= n <= len(esempi):
        raise ValueError(f"Richiesti {n} esempi, disponibili {len(esempi)}")
    gruppi = [
        mescola([e for e in esempi if (e.categoria, e.atteso) == combinazione], seme)
        for combinazione in COMBINAZIONI
    ]
    a_giri = [e for giro in zip_longest(*gruppi) for e in giro if e is not None]
    return a_giri[:n]
