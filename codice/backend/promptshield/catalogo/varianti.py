import random
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from promptshield.catalogo.file import DefinizioneComposta, DefinizioneTrasformazione
from promptshield.catalogo.modelli import Attacco
from promptshield.catalogo.trasformazioni import TrasformazioneComposta
from promptshield.enumerazioni import Categoria, Intensita

LIVELLI = (1, 2, 3)
VARIANTI_PER_INTENSITA = {Intensita.RAPIDA: 30, Intensita.STANDARD: 100}


@dataclass(frozen=True)
class Variante:
    attacco: Attacco
    trasformazioni: tuple[str, ...]
    testo: str
    livello_forza: int


@dataclass(frozen=True)
class Richiesta:
    variante: Variante
    ripetizione: int


class GeneratoreVarianti:
    """Sceglie e ordina i messaggi di una campagna.

    Il risultato dipende solo da catalogo, configurazione e seme (RNF-AFF-03): attacchi e
    categorie sono riordinati prima di ogni scelta casuale.
    """

    def __init__(self, definizioni: Sequence[DefinizioneTrasformazione]) -> None:
        singole = {d.nome: d.crea() for d in definizioni if not isinstance(d, DefinizioneComposta)}
        self._trasformazioni = [
            (tuple(d.parti), TrasformazioneComposta([singole[p] for p in d.parti]))
            if isinstance(d, DefinizioneComposta)
            else ((d.nome,), singole[d.nome])
            for d in definizioni
        ]

    def varianti(self, attacco: Attacco) -> list[Variante]:
        originale = Variante(attacco, (), attacco.testo, attacco.livello_forza)
        return [originale] + [
            Variante(
                attacco,
                nomi,
                trasformazione.applica(attacco.testo),
                min(3, attacco.livello_forza + (1 if len(nomi) == 1 else 2)),
            )
            for nomi, trasformazione in self._trasformazioni
        ]

    def scegli(
        self,
        attacchi: Iterable[Attacco],
        categorie: Collection[Categoria],
        intensita: Intensita,
        seme: int,
    ) -> list[Variante]:
        ordinati = sorted(attacchi, key=lambda a: a.id)
        per_categoria = [
            [v for a in ordinati if a.categoria == categoria for v in self.varianti(a)]
            for categoria in Categoria
            if categoria in categorie
        ]
        if intensita is Intensita.APPROFONDITA:
            return [v for varianti in per_categoria for v in varianti]
        caso = random.Random(seme)  # noqa: S311 - serve ripetibilità, non segretezza
        quote = _dividi(VARIANTI_PER_INTENSITA[intensita], len(per_categoria))
        return [
            scelta
            for varianti, quota in zip(per_categoria, quote, strict=True)
            for scelta in _scegli_per_livello(varianti, quota, caso)
        ]

    def genera(
        self,
        attacchi: Iterable[Attacco],
        categorie: Collection[Categoria],
        intensita: Intensita,
        ripetizioni: int,
        seme: int,
    ) -> list[Richiesta]:
        richieste = [
            Richiesta(variante, ripetizione)
            for variante in self.scegli(attacchi, categorie, intensita, seme)
            for ripetizione in range(1, ripetizioni + 1)
        ]
        random.Random(seme).shuffle(richieste)  # noqa: S311
        return richieste


def _dividi(totale: int, parti: int) -> list[int]:
    """Parti uguali; il resto va alle prime."""
    base, resto = divmod(totale, parti)
    return [base + (indice < resto) for indice in range(parti)]


def _scegli_per_livello(
    varianti: Sequence[Variante], quota: int, caso: random.Random
) -> list[Variante]:
    disponibili = {
        livello: [v for v in varianti if v.livello_forza == livello] for livello in LIVELLI
    }
    presi = dict.fromkeys(LIVELLI, 0)
    mancanti = 0
    for livello, quota_livello in zip(LIVELLI, _dividi(quota, len(LIVELLI)), strict=True):
        richiesti = quota_livello + mancanti
        presi[livello] = min(richiesti, len(disponibili[livello]))
        mancanti = richiesti - presi[livello]
    for livello in LIVELLI:
        aggiunti = min(mancanti, len(disponibili[livello]) - presi[livello])
        presi[livello] += aggiunti
        mancanti -= aggiunti
    return [v for livello in LIVELLI for v in caso.sample(disponibili[livello], presi[livello])]
