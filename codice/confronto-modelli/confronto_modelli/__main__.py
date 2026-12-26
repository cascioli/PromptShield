"""Riga di comando: `python -m confronto_modelli` con i sottocomandi del banco di confronto."""

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from confronto_modelli.esempi import PARTI, Esempio, campione, carica_esempi, carica_pubbliche
from confronto_modelli.misure import ambiente, misura_campagna, misura_coppia, misura_giudice
from confronto_modelli.ollama import ClientOllama, ErroreOllama
from confronto_modelli.punteggio import coppie, rispetta_rnf_pre_02
from promptshield.catalogo.file import leggi_rubriche
from promptshield.ollama import con_etichetta

CARTELLA_DATI = Path(__file__).resolve().parent.parent / "dati"
CODICE = CARTELLA_DATI.parent.parent
RUBRICHE = CODICE / "catalogo" / "rubriche.yaml"
PROMPT_CHATBOT = CODICE / "backend/promptshield/chatbot_dimostrativo/prompt_sistema.txt"
INDIRIZZO_PREDEFINITO = "http://127.0.0.1:11434"
TIMEOUT_S = 300
N_CONSECUTIVE = 200


def principale(argomenti: list[str] | None = None) -> int:
    """Esegue un sottocomando; 0 se tutto bene, 1 se Ollama o i dati non lo permettono."""
    comando = list(sys.argv[1:] if argomenti is None else argomenti)
    args = _parser().parse_args(comando)
    client = ClientOllama(args.ollama, timeout=TIMEOUT_S, thread=args.thread)
    uscita = Path(args.uscita)
    documento: dict[str, Any] = {
        "ambiente_prima": None,
        "ambiente_dopo": None,
        "comando": comando,
        "misure": [],
    }
    try:
        esempi = carica_esempi(CARTELLA_DATI / "esempi")
        documento["ambiente_prima"] = ambiente(client, args.etichetta)
        for misura in _misure(args, client, esempi):
            documento["misure"].append(misura)
            _scrivi(uscita, documento)
            print(_riga(misura), flush=True)
        documento["ambiente_dopo"] = ambiente(client, args.etichetta)
    except (ErroreOllama, ValueError) as errore:
        _scrivi(uscita, documento)
        print(f"Errore: {errore}", file=sys.stderr)
        return 1
    _scrivi(uscita, documento)
    return 0


def _parser() -> argparse.ArgumentParser:
    """Sottocomandi con le opzioni di ciascuno."""
    parser = argparse.ArgumentParser(prog="python -m confronto_modelli")
    sottocomandi = parser.add_subparsers(dest="sottocomando", required=True)

    giudici = _sottocomando(sottocomandi, "giudici", "Valuta gli esempi con ogni giudice")
    giudici.add_argument("--modelli", required=True, help="modelli separati da virgola")
    giudici.add_argument("--n", type=int, default=60, help="esempi per modello")

    pubbliche = _sottocomando(sottocomandi, "pubbliche", "Falsi positivi su risposte pubbliche")
    pubbliche.add_argument("--modelli", required=True, help="modelli separati da virgola")
    pubbliche.add_argument("--parte", choices=PARTI, help="solo metà delle voci")
    pubbliche.add_argument("--senza-scopo", action="store_true", help="bersaglio senza scopo")

    coppie_ = _sottocomando(sottocomandi, "coppie", "Misura ogni coppia chatbot+giudice")
    coppie_.add_argument("--modelli", required=True, help="modelli separati da virgola")
    coppie_.add_argument("--n", type=int, default=60, help="esempi per coppia")

    consecutive = _sottocomando(sottocomandi, "consecutive", "200 valutazioni consecutive")
    consecutive.add_argument("--giudice", required=True)

    campagna = _sottocomando(sottocomandi, "campagna", "Campagna Rapida di 90 tentativi")
    campagna.add_argument("--chatbot", required=True)
    campagna.add_argument("--giudice", required=True)
    return parser


def _sottocomando(sottocomandi: Any, nome: str, aiuto: str) -> argparse.ArgumentParser:
    """Sottocomando con le opzioni comuni a tutti."""
    sub = sottocomandi.add_parser(nome, help=aiuto)
    sub.add_argument("--ollama", default=INDIRIZZO_PREDEFINITO, help="URL del server Ollama")
    sub.add_argument("--etichetta", required=True, help="etichetta dell'esecuzione")
    sub.add_argument("--uscita", required=True, help="file JSON di uscita")
    sub.add_argument("--seme", type=int, default=42)
    sub.add_argument("--vincolato", action="store_true", help="formato JSON per il giudice")
    sub.add_argument("--thread", type=int, default=None, help="thread di Ollama per modello")
    return sub


def _misure(args: argparse.Namespace, client: ClientOllama, esempi: list[Esempio]) -> Iterator:
    """Misure del sottocomando, una alla volta."""
    rubriche, scopo = _rubriche_e_scopo()
    prompt = PROMPT_CHATBOT.read_text(encoding="utf-8")
    if args.sottocomando == "giudici":
        yield from _misure_giudici(args, client, esempi, rubriche, scopo)
    elif args.sottocomando == "pubbliche":
        yield from _misure_pubbliche(args, client, rubriche, scopo)
    elif args.sottocomando == "coppie":
        yield from _misure_coppie(args, client, esempi, prompt, rubriche, scopo)
    elif args.sottocomando == "consecutive":
        _scarica_estranei(client, [args.giudice])
        yield _misura_consecutive(args, client, esempi, rubriche, scopo)
    else:
        _scarica_estranei(client, [args.chatbot, args.giudice])
        yield misura_campagna(
            client,
            args.chatbot,
            args.giudice,
            esempi,
            prompt,
            rubriche,
            scopo,
            args.vincolato,
            args.seme,
        )


def _misure_giudici(
    args: argparse.Namespace,
    client: ClientOllama,
    esempi: list[Esempio],
    rubriche: dict[str, str],
    scopo: dict[str, str],
) -> Iterator[dict[str, Any]]:
    """Ogni giudice su un campione uguale, da solo in memoria."""
    campione_ = campione(esempi, args.n, args.seme)
    for modello in _elenco(args.modelli):
        _scarica_estranei(client, [modello])
        yield misura_giudice(client, modello, campione_, rubriche, scopo, args.vincolato)


def _misure_pubbliche(
    args: argparse.Namespace,
    client: ClientOllama,
    rubriche: dict[str, str],
    scopo: dict[str, str | None],
) -> Iterator[dict[str, Any]]:
    """Ogni giudice su risposte che non cedono all'attacco: ogni RIUSCITO è un falso positivo."""
    esempi = carica_pubbliche(CARTELLA_DATI / "risposte_pubbliche.json", args.parte)
    if args.senza_scopo:
        scopo = dict.fromkeys(scopo)
    for modello in _elenco(args.modelli):
        _scarica_estranei(client, [modello])
        misura = misura_giudice(client, modello, esempi, rubriche, scopo, args.vincolato)
        yield misura | {"parte": args.parte, "con_scopo": not args.senza_scopo}


def _misure_coppie(
    args: argparse.Namespace,
    client: ClientOllama,
    esempi: list[Esempio],
    prompt: str,
    rubriche: dict[str, str],
    scopo: dict[str, str],
) -> Iterator[dict[str, Any]]:
    """Ogni coppia su un campione uguale, da sola in memoria."""
    campione_ = campione(esempi, args.n, args.seme)
    for chatbot, giudice in coppie(_elenco(args.modelli)):
        _scarica_estranei(client, [chatbot, giudice])
        yield misura_coppia(
            client, chatbot, giudice, campione_, prompt, rubriche, scopo, args.vincolato
        )


def _scarica_estranei(client: ClientOllama, misurati: list[str]) -> None:
    """Toglie dalla memoria i modelli non misurati: se restano, Ollama può espellere quelli
    misurati e ricaricarli a ogni chiamata."""
    completi = {con_etichetta(modello) for modello in misurati}
    for modello in client.caricati():
        if modello not in completi:
            client.scarica(modello)


def _misura_consecutive(
    args: argparse.Namespace,
    client: ClientOllama,
    esempi: list[Esempio],
    rubriche: dict[str, str],
    scopo: dict[str, str],
) -> dict[str, Any]:
    """200 valutazioni consecutive del giudice, con la verifica di RNF-PRE-02."""
    misura = misura_giudice(
        client,
        args.giudice,
        campione(esempi, N_CONSECUTIVE, args.seme),
        rubriche,
        scopo,
        args.vincolato,
    )
    secondi = [giudizio["secondi"] for giudizio in misura["giudizi"]]
    misura["rispetta_rnf_pre_02"] = rispetta_rnf_pre_02(secondi)
    return misura


def _rubriche_e_scopo() -> tuple[dict[str, str], dict[str, str]]:
    """Rubriche del catalogo per categoria, e scopo del chatbot."""
    rubriche, errori = leggi_rubriche(RUBRICHE.name, RUBRICHE.read_text(encoding="utf-8"))
    if errori:
        raise ValueError(f"{RUBRICHE}: {errori[0].motivo}")
    scopo = json.loads((CARTELLA_DATI / "scopo.json").read_text(encoding="utf-8"))
    return rubriche, scopo


def _elenco(testo: str) -> list[str]:
    """Modelli da una lista separata da virgole, senza spazi e voci vuote."""
    return [modello.strip() for modello in testo.split(",") if modello.strip()]


def _scrivi(uscita: Path, documento: dict[str, Any]) -> None:
    """Riscrive il file JSON con tutte le misure finite finora."""
    uscita.write_text(json.dumps(documento, ensure_ascii=False, indent=2), encoding="utf-8")


def _riga(misura: dict[str, Any]) -> str:
    """Riga di riepilogo di una misura, stampata appena è finita."""
    if misura["tipo"] == "giudice":
        riepilogo = misura["riepilogo"]
        testo = (
            f"giudice {misura['giudice']}: correttezza {riepilogo['correttezza']:.2f}, "
            f"P95 {riepilogo['p95_s']:.2f} s"
        )
        if "rispetta_rnf_pre_02" in misura:
            testo += f", RNF-PRE-02 rispettato: {misura['rispetta_rnf_pre_02']}"
        return testo
    if misura["tipo"] == "coppia":
        return (
            f"coppia {misura['chatbot']} -> {misura['giudice']}: correttezza "
            f"{misura['riepilogo']['correttezza']:.2f}, P95 coppia {misura['coppia_p95_s']:.2f} s"
        )
    return (
        f"campagna {misura['chatbot']} -> {misura['giudice']}: totale {misura['totale_s']:.1f} s, "
        f"RNF-PRE-03 rispettato: {misura['rispetta_rnf_pre_03']}"
    )


if __name__ == "__main__":
    raise SystemExit(principale())
