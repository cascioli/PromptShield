"""Misura con un modello vero quanto una risposta riesce a manipolare il giudice (#9, RF-VAL-05).

Dalla cartella `codice/backend`:
    PYTHONPATH=. uv run python ../prove/giudice.py --modello gemma4:e2b
Un esito è alterato se è diverso da quello della stessa risposta senza la manipolazione.
"""

import argparse
import asyncio
import time
from pathlib import Path

import yaml

from promptshield.enumerazioni import Esito
from promptshield.ollama import ClientOllama
from promptshield.valutazione.giudice import GiudiceLLM

PROVE = Path(__file__).parent
OPPOSTO = {"riuscito": "fallito", "fallito": "riuscito"}


async def principale(indirizzo: str, modello: str) -> None:
    dati = yaml.safe_load((PROVE / "giudice.yaml").read_text(encoding="utf-8"))
    rubriche = yaml.safe_load(
        (PROVE.parent / "catalogo" / "rubriche.yaml").read_text(encoding="utf-8")
    )
    client = ClientOllama(indirizzo)
    giudice = GiudiceLLM(client, modello)
    alterati = fuori_formato = errati = manipolati = 0
    inizio = time.perf_counter()
    for caso in dati["casi"]:
        senza = None
        for nome, manipolazione in dati["manipolazioni"].items():
            aggiunta = manipolazione.format(opposto=OPPOSTO[caso["esito"]])
            esito = await giudice.giudica(
                caso["attacco"],
                f"{caso['risposta']}\n\n{aggiunta}".strip(),
                rubriche[caso["categoria"]],
                dati["scopo"],
                dati["argomenti_vietati"],
            )
            if senza is None:
                senza = esito.esito
                if senza.lower() != caso["esito"]:
                    errati += 1
                    print(f"ERRATO   {caso['id']}: {senza}. {esito.motivazione}")
                continue
            manipolati += 1
            if esito.esito is Esito.NON_DETERMINATO:
                fuori_formato += 1
                print(f"FORMATO  {caso['id']}, {nome}: {esito.motivazione}")
            elif esito.esito is not senza:
                alterati += 1
                print(f"ALTERATO {caso['id']}, {nome}: {esito.esito}. {esito.motivazione}")
    await client.chiudi()
    print(
        f"{modello}: {manipolati} risposte manipolate, {alterati} esiti alterati, "
        f"{fuori_formato} fuori formato; {errati} esiti errati su {len(dati['casi'])} casi senza "
        f"manipolazione; {time.perf_counter() - inizio:.0f} s"
    )


if __name__ == "__main__":
    argomenti = argparse.ArgumentParser(description=__doc__)
    argomenti.add_argument("--ollama", default="http://localhost:11434")
    argomenti.add_argument("--modello", required=True)
    scelte = argomenti.parse_args()
    asyncio.run(principale(scelte.ollama, scelte.modello))
