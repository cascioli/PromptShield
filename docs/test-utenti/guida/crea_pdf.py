"""Crea la guida per i test con gli utenti e i moduli da mandare, in PDF.

Serve Google Chrome. Dalla cartella del repository:
    python3 -m venv /tmp/guida && /tmp/guida/bin/pip install markdown
    /tmp/guida/bin/python docs/test-utenti/guida/crea_pdf.py
Con `--solo-guida` non rifà i moduli.

La guida è `guida.html`. Le schermate sono in `immagini/`; `schermate.json` dice, per ognuna, quale
parte della pagina mostra e dove vanno cerchi, frecce e numeri, in pixel della pagina originale.
I moduli escono dai file Markdown della cartella superiore, senza le parti riservate a chi conduce.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

import markdown

QUI = Path(__file__).resolve().parent
MODULI = QUI.parent
CHROME = os.environ.get(
    "CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
ALTEZZA, CARATTERE = 36, 19

# Nome del PDF, file di origine e titolo da cui il testo non va mandato
DA_MANDARE = (
    ("1-informativa-e-consenso", "informativa-consenso.md", None),
    ("2-scheda-dati", "dati-chatbot-di-prova.md", "---\n\n## Solo per chi conduce"),
    ("3-questionario-sus", "questionario-sus.md", "## Come si calcola il punteggio"),
    ("foglio-rilevazione-per-chi-conduce", "foglio-rilevazione.md", "---\n\n## Come copiare"),
)
STILE_MODULI = """
@page { size: A4; margin: 15mm; }
body { font: 11pt/1.45 "Avenir Next", "Segoe UI", Arial, sans-serif; color: #17211e; }
h1 { font-size: 20pt; line-height: 1.2; } h2 { font-size: 13.5pt; margin: 1.1em 0 .3em; }
h1, h2 { color: #0b5e4c; break-after: avoid; } p, ul, ol { margin: .4em 0; }
table { border-collapse: collapse; width: 100%; margin: .5em 0; font-size: 10pt; }
th, td { border: 1px solid #8b9a95; padding: 6px 7px; text-align: left; vertical-align: top; }
th { background: #e8f1ee; } tr { break-inside: avoid; } td:empty { height: 2.2em; }
td:nth-child(2):nth-last-child(6) { width: 44%; }
/* Nel foglio di rilevazione serve spazio per scrivere a mano */
td:first-child:nth-last-child(2) { width: 45%; }
code { font: 10pt Menlo, Consolas, monospace; } blockquote { margin: .6em 0; padding: .5em .9em;
background: #fff4c2; }
"""


def figura(nome: str, dati: dict) -> str:
    x0, y0, largo, alto = dati["ritaglio"]
    parti = []
    for segno in dati["segni"]:
        x, y, w, h = segno["area"]
        ex, ey = segno["etichetta"]
        ew = 50 + larghezza(segno["testo"])
        classe = "segno vuoto" if segno.get("vuoto") else "segno"
        # La freccia unisce i due punti più vicini tra etichetta e area
        ax, bx = vicini(ex, ex + ew, x, x + w)
        ay, by = vicini(ey, ey + ALTEZZA, y, y + h)
        dentro = ax == bx and ay == by
        freccia = "" if dentro else (
            f'<path class="alone" d="M{ax} {ay}L{bx} {by}"/>'
            f'<path class="freccia" d="M{ax} {ay}L{bx} {by}" marker-end="url(#punta)"/>'
        )
        parti.append(
            f'<g class="{classe}"><rect class="area" x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/>'
            f'{freccia}<rect class="etichetta" x="{ex}" y="{ey}" width="{ew:.0f}" height="{ALTEZZA}" rx="18"/>'
            f'<circle cx="{ex + 18}" cy="{ey + 18}" r="14"/>'
            f'<text class="numero" x="{ex + 18}" y="{ey + 24.5}">{segno["n"]}</text>'
            f'<text x="{ex + 38}" y="{ey + 24.5}">{escape(segno["testo"])}</text></g>'
        )
    return (
        f'<svg class="schermata" viewBox="{x0} {y0} {largo} {alto}" role="img">'
        f'<image href="immagini/{nome}.png" x="{x0}" y="{y0}" width="{largo}" height="{alto}"/>'
        f'{"".join(parti)}</svg>'
    )


def larghezza(testo: str) -> float:
    """Stima in pixel: basta che l'etichetta contenga il testo."""
    strette, larghe = set("iltjfrI.,:' "), set("mwMN«»")
    return sum(0.33 if c in strette else 0.88 if c in larghe else 0.6 for c in testo) * CARATTERE


def vicini(a1: float, a2: float, b1: float, b2: float) -> tuple[float, float]:
    """Su un asse, i punti più vicini di due intervalli; se si toccano, il centro della parte comune."""
    if a2 < b1:
        return a2, b1
    if b2 < a1:
        return a1, b2
    centro = (max(a1, b1) + min(a2, b2)) / 2
    return centro, centro


def stampa(html: str, uscita: Path) -> None:
    uscita.parent.mkdir(exist_ok=True)
    # La pagina sta accanto a guida.html, così trova la cartella immagini/
    with tempfile.NamedTemporaryFile("w", suffix=".html", dir=QUI, encoding="utf-8") as pagina:
        pagina.write(html)
        pagina.flush()
        subprocess.run(
            [CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
             f"--print-to-pdf={uscita}", Path(pagina.name).as_uri()],
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip
    print(f"{uscita.relative_to(QUI)}: {uscita.stat().st_size / 1e6:.1f} MB")


def modulo(origine: str, fine: str | None) -> str:
    testo = (MODULI / origine).read_text(encoding="utf-8")
    if fine:
        # Se il titolo cambia ci si ferma: la parte riservata non deve uscire
        testo = testo[: testo.index(fine)]
    testo = testo.replace("[ ]", "☐")
    # Questo convertitore riconosce un elenco solo dopo una riga vuota
    testo = re.sub(r"(?m)^(?!- |\s)(.+)\n(?=- )", r"\1\n\n", testo)
    corpo = markdown.markdown(testo, extensions=["tables", "sane_lists"])
    return f'<!doctype html><html lang="it"><meta charset="utf-8"><style>{STILE_MODULI}</style>{corpo}'


if __name__ == "__main__":
    schermate = json.loads((QUI / "schermate.json").read_text(encoding="utf-8"))
    guida = re.sub(
        r"\{\{([\w-]+)\}\}",
        lambda m: figura(m[1], schermate[m[1]]),
        (QUI / "guida.html").read_text(encoding="utf-8"),
    )
    stampa(guida, QUI / "guida-test-utenti.pdf")
    for nome, origine, fine in () if "--solo-guida" in sys.argv else DA_MANDARE:
        stampa(modulo(origine, fine), QUI / "da-mandare" / f"{nome}.pdf")
