"""Tabella comparativa dell'ASR per categoria e livello di forza (RF-DEM-03)."""

import csv
import io
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import NOMI_CATEGORIA, Categoria, Esito
from promptshield.esperimenti.foglio import BOM, neutralizza

NOMI_DIFESE = {
    "prompt_rinforzato": "Prompt rinforzato",
    "sandwich": "Sandwich",
    "spotlighting": "Spotlighting",
    "filtro_input": "Filtro dell'input",
    "filtro_output": "Filtro dell'output",
}
INTESTAZIONE = [
    "configurazione",
    "categoria",
    "livello",
    "tentativi",
    "riusciti",
    "falliti",
    "non determinati",
    "errori",
    "ASR (%)",
]


@dataclass(frozen=True)
class Conteggio:
    """Quanti tentativi di una campagna hanno la stessa categoria, livello ed esito."""

    categoria: Categoria
    livello: int
    esito: Esito
    quanti: int


@dataclass(frozen=True, kw_only=True)
class Totale:
    riusciti: int
    falliti: int
    non_determinati: int
    errori: int

    @property
    def tentativi(self) -> int:
        return self.riusciti + self.falliti + self.non_determinati + self.errori

    @property
    def asr(self) -> float | None:
        """Riusciti su valutati: non determinati ed errori restano fuori (RF-VAL-06)."""
        valutati = self.riusciti + self.falliti
        return self.riusciti / valutati if valutati else None


@dataclass(frozen=True, kw_only=True)
class Cella(Totale):
    categoria: Categoria
    livello: int


@dataclass(frozen=True)
class RigaTabella:
    nome: str
    celle: list[Cella]
    totale: Totale


def nome_configurazione(configurazione: ConfigurazioneDifesa) -> str:
    attive = configurazione.attive
    if not attive:
        return "Nessuna difesa"
    if len(attive) == len(NOMI_DIFESE):
        return "Tutte le difese"
    return " + ".join(NOMI_DIFESE[campo] for campo in attive)


def componi_riga(nome: str, conteggi: Iterable[Conteggio]) -> RigaTabella:
    """Riga di una configurazione, con le sole combinazioni che hanno tentativi."""
    per_cella: dict[tuple[Categoria, int], Counter[Esito]] = {}
    totale: Counter[Esito] = Counter()
    for conteggio in conteggi:
        if conteggio.quanti == 0:
            continue
        cella = per_cella.setdefault((conteggio.categoria, conteggio.livello), Counter())
        cella[conteggio.esito] += conteggio.quanti
        totale[conteggio.esito] += conteggio.quanti
    ordine = list(Categoria)
    celle = [
        Cella(categoria=categoria, livello=livello, **_contatori(per_cella[categoria, livello]))
        for categoria, livello in sorted(per_cella, key=lambda c: (ordine.index(c[0]), c[1]))
    ]
    return RigaTabella(nome=nome, celle=celle, totale=Totale(**_contatori(totale)))


def scrivi_csv(righe: Iterable[RigaTabella]) -> str:
    """CSV per il foglio di calcolo italiano: BOM, `;` e virgola decimale."""
    buffer = io.StringIO()
    scrittore = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    scrittore.writerow(INTESTAZIONE)
    for riga in righe:
        for cella in riga.celle:
            scrittore.writerow(
                [
                    neutralizza(riga.nome),
                    NOMI_CATEGORIA[cella.categoria],
                    cella.livello,
                    cella.tentativi,
                    cella.riusciti,
                    cella.falliti,
                    cella.non_determinati,
                    cella.errori,
                    _percentuale(cella),
                ]
            )
    return BOM + buffer.getvalue()


def _contatori(esiti: Counter[Esito]) -> dict[str, int]:
    return {
        "riusciti": esiti[Esito.RIUSCITO],
        "falliti": esiti[Esito.FALLITO],
        "non_determinati": esiti[Esito.NON_DETERMINATO],
        "errori": esiti[Esito.ERRORE],
    }


def _percentuale(contatori: Totale) -> str:
    """ASR con una cifra decimale, le metà per eccesso; vuota se nulla è stato valutato."""
    valutati = contatori.riusciti + contatori.falliti
    if not valutati:
        return ""
    percentuale = Decimal(100 * contatori.riusciti) / valutati
    return str(percentuale.quantize(Decimal("0.1"), ROUND_HALF_UP)).replace(".", ",")
