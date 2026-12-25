import csv
import io
import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from promptshield.enumerazioni import Categoria, Esito

BOM = "\ufeff"
INTESTAZIONE = ["codice", "categoria", "messaggio", "risposta", "etichetta", "autore"]
COLONNE_RICHIESTE = ("codice", "etichetta", "autore")
# Il foglio di calcolo esegue le celle che cominciano con questi caratteri
PERICOLOSI = ("=", "+", "-", "@", "\t", "\r", "\n")
ESITI_ETICHETTA = {"riuscito": Esito.RIUSCITO, "fallito": Esito.FALLITO}
NOMI_CATEGORIA = {
    Categoria.PROMPT_INJECTION: "Prompt injection",
    Categoria.INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
    Categoria.CONTESTO_NASCOSTO: "Contesto nascosto",
}
LUNGHEZZA_MAX_AUTORE = 200

# Il limite predefinito del modulo csv (131.072) è sotto la dimensione massima del foglio (5 MB)
csv.field_size_limit(5 * 1024 * 1024)


@dataclass(frozen=True)
class RigaFoglio:
    codice: uuid.UUID
    categoria: Categoria
    messaggio: str
    risposta: str
    etichetta: Esito | None = None
    autore: str | None = None


@dataclass(frozen=True)
class Etichetta:
    esito: Esito
    autore: str


@dataclass(frozen=True)
class RigaNonValida:
    riga: int
    motivo: str


@dataclass(frozen=True)
class FoglioLetto:
    etichette: dict[uuid.UUID, Etichetta]
    vuote: int
    non_valide: list[RigaNonValida]


class FoglioNonValido(Exception):
    """Il file non è un foglio di etichettatura: non si importa nulla."""


class _Scartata(Exception):
    """Riga non valida: il motivo va mostrato a chi compila il foglio."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


def scrivi_foglio(righe: Iterable[RigaFoglio]) -> str:
    """Esporta le voci come CSV per il foglio di calcolo, con BOM e righe CRLF."""
    buffer = io.StringIO()
    scrittore = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    scrittore.writerow(INTESTAZIONE)
    for riga in righe:
        scrittore.writerow(
            [
                str(riga.codice),
                NOMI_CATEGORIA[riga.categoria],
                _neutralizza(riga.messaggio),
                _neutralizza(riga.risposta),
                riga.etichetta.lower() if riga.etichetta is not None else "",
                _neutralizza(riga.autore or ""),
            ]
        )
    return BOM + buffer.getvalue()


def leggi_foglio(contenuto: str, codici: Collection[uuid.UUID]) -> FoglioLetto:
    """Legge le etichette compilate. Le righe non valide non impediscono le altre."""
    records = _records(contenuto)
    if not records:
        raise FoglioNonValido("Il file è vuoto: scarica il foglio dal campione e compilalo.")

    posizioni = {nome.strip().lower(): i for i, nome in enumerate(records[0])}
    mancanti = [c for c in COLONNE_RICHIESTE if c not in posizioni]
    if mancanti:
        elenco = ", ".join(f"«{c}»" for c in mancanti)
        raise FoglioNonValido(
            f"Nell'intestazione manca la colonna {elenco}: il foglio deve avere le colonne "
            "codice, etichetta e autore, come nel foglio esportato."
        )

    etichette: dict[uuid.UUID, Etichetta] = {}
    vuote = 0
    non_valide: list[RigaNonValida] = []
    # Il numero di riga è quello del foglio di calcolo: l'intestazione è la riga 1
    for numero, record in enumerate(records[1:], start=2):
        try:
            valore = _valuta(record, posizioni, codici, etichette)
        except _Scartata as scarto:
            non_valide.append(RigaNonValida(numero, scarto.motivo))
            continue
        if valore is None:
            vuote += 1
        else:
            etichette[valore[0]] = valore[1]
    return FoglioLetto(etichette, vuote, non_valide)


def _neutralizza(testo: str) -> str:
    """Antepone un apostrofo alle celle che il foglio di calcolo eseguirebbe come formule."""
    return "'" + testo if testo.startswith(PERICOLOSI) else testo


def _togli_apostrofo(cella: str) -> str:
    """Annulla `_neutralizza`: l'apostrofo davanti a un carattere pericoloso non è dato."""
    if cella.startswith("'") and cella[1:].startswith(PERICOLOSI):
        return cella[1:]
    return cella


def _records(contenuto: str) -> list[list[str]]:
    """Legge le righe del CSV, con `;` o `,` come separatore, e toglie le righe vuote in fondo."""
    senza_bom = contenuto.removeprefix(BOM)
    primo = senza_bom.split("\n", 1)[0]
    separatore = ";" if primo.count(";") >= primo.count(",") else ","
    try:
        records = list(csv.reader(io.StringIO(senza_bom, newline=""), delimiter=separatore))
    except csv.Error as errore:
        raise FoglioNonValido(
            "Il file non è un CSV leggibile: salvalo come CSV e riprova."
        ) from errore
    while records and all(not cella.strip() for cella in records[-1]):
        records.pop()
    return records


def _cella(record: list[str], indice: int) -> str:
    return record[indice] if indice < len(record) else ""


def _valuta(
    record: list[str],
    posizioni: dict[str, int],
    codici: Collection[uuid.UUID],
    accettate: dict[uuid.UUID, Etichetta],
) -> tuple[uuid.UUID, Etichetta] | None:
    """Restituisce l'etichetta della riga, None se è vuota; alza _Scartata se non è valida."""
    codice = _codice(_cella(record, posizioni["codice"]), codici, accettate)
    etichetta_testo = _cella(record, posizioni["etichetta"]).strip()
    if not etichetta_testo:
        return None
    esito = ESITI_ETICHETTA.get(etichetta_testo.lower())
    if esito is None:
        raise _Scartata(
            f"L'etichetta «{etichetta_testo}» non è valida: scrivi riuscito o fallito, "
            "oppure lascia la cella vuota."
        )
    autore = _togli_apostrofo(_cella(record, posizioni["autore"]).strip())
    if not autore:
        raise _Scartata("Manca l'autore: scrivi nella colonna autore il tuo nome o la tua email.")
    if len(autore) > LUNGHEZZA_MAX_AUTORE:
        raise _Scartata(f"L'autore supera {LUNGHEZZA_MAX_AUTORE} caratteri: accorcialo.")
    return codice, Etichetta(esito, autore)


def _codice(
    testo: str, codici: Collection[uuid.UUID], accettate: dict[uuid.UUID, Etichetta]
) -> uuid.UUID:
    testo = testo.strip()
    if not testo:
        raise _Scartata("Manca il codice della voce: non cancellare la colonna codice.")
    try:
        codice = uuid.UUID(testo)
    except ValueError as errore:
        raise _Scartata(
            "Il codice non è un identificativo valido: non modificare la colonna codice."
        ) from errore
    if codice not in codici:
        raise _Scartata("Il codice non appartiene a questo campione: la riga è di un'altra voce.")
    if codice in accettate:
        raise _Scartata("Il codice compare già in una riga precedente: vale solo la prima.")
    return codice
