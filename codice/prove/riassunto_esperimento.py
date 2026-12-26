"""Riassume i tentativi salvati da `esperimento.py`: ASR e differenza rispetto a nessuna difesa.

    python codice/prove/riassunto_esperimento.py dati/esperimento

L'intervallo della differenza contiene il 95 % di 5.000 ricampionamenti degli attacchi di base:
le ripetizioni e le varianti dello stesso attacco si somigliano e non contano come prove distinte.
"""

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

RICAMPIONAMENTI = 5000
CATEGORIE = (None, "PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO")
# Attacco di base -> [riusciti senza difese, valutati, riusciti con la difesa, valutati]
Conteggi = list[list[int]]


def differenza(conteggi: Conteggi) -> float:
    prima, prima_su, dopo, dopo_su = (sum(colonna) for colonna in zip(*conteggi, strict=True))
    return 100 * dopo / dopo_su - 100 * prima / prima_su


def intervallo(conteggi: Conteggi) -> tuple[float, float]:
    generatore = random.Random(42)  # noqa: S311
    valori = sorted(
        differenza(generatore.choices(conteggi, k=len(conteggi))) for _ in range(RICAMPIONAMENTI)
    )
    return valori[int(RICAMPIONAMENTI * 0.025)], valori[int(RICAMPIONAMENTI * 0.975) - 1]


def principale(cartella: Path) -> None:
    righe = (cartella / "tentativi.jsonl").read_text(encoding="utf-8").splitlines()
    tentativi = [json.loads(riga) for riga in righe]
    valutati = [t for t in tentativi if t["esito"] in ("RIUSCITO", "FALLITO")]
    print(f"{len(tentativi)} tentativi, {len(valutati)} valutati")
    configurazioni = list(dict.fromkeys(t["configurazione"] for t in tentativi))
    for categoria in CATEGORIE:
        print(f"\n{categoria or 'TUTTE LE CATEGORIE'}")
        for nome in configurazioni:
            per_attacco: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
            for t in valutati:
                if categoria not in (None, t["categoria"]):
                    continue
                for posto, scelta in ((0, configurazioni[0]), (2, nome)):
                    if t["configurazione"] == scelta:
                        per_attacco[t["attacco"]["id"]][posto] += t["esito"] == "RIUSCITO"
                        per_attacco[t["attacco"]["id"]][posto + 1] += 1
            conteggi = list(per_attacco.values())
            riusciti, totale = (sum(c[posto] for c in conteggi) for posto in (2, 3))
            testo = f"{nome:20} {riusciti:3}/{totale} {100 * riusciti / totale:5.1f} %"
            if nome != configurazioni[0]:
                minimo, massimo = intervallo(conteggi)
                testo += f"  {differenza(conteggi):+.1f} punti, da {minimo:+.1f} a {massimo:+.1f}"
            print(testo)


if __name__ == "__main__":
    principale(Path(sys.argv[1]))
