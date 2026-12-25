import random
import uuid
from collections.abc import Mapping, Sequence

from promptshield.enumerazioni import Categoria


class TentativiInsufficienti(Exception):
    """Meno tentativi ammessi del campione richiesto."""

    def __init__(self, disponibili: int) -> None:
        super().__init__(f"Ci sono solo {disponibili} tentativi ammessi per il campione")
        self.disponibili = disponibili


def estrai(
    ammessi: Mapping[Categoria, Sequence[uuid.UUID]], n: int, caso: random.Random
) -> list[uuid.UUID]:
    """Estrae n tentativi distinti, a caso e bilanciati per categoria, in ordine mescolato."""
    if n < 1:
        raise ValueError("Il campione deve avere almeno un tentativo")
    disponibili = sum(len(ids) for ids in ammessi.values())
    if disponibili < n:
        raise TentativiInsufficienti(disponibili)

    quote = _quote(ammessi, n)
    estratti = [
        id_
        for categoria in Categoria
        for id_ in caso.sample(ammessi.get(categoria, []), quote.get(categoria, 0))
    ]
    caso.shuffle(estratti)
    return estratti


def _quote(ammessi: Mapping[Categoria, Sequence[uuid.UUID]], n: int) -> dict[Categoria, int]:
    """Quote uguali tra le categorie con tentativi; il resto va alle prime nell'ordine
    dell'enumerazione, e la parte che una categoria non copre passa alle altre."""
    capienza = {c: len(ammessi.get(c, [])) for c in Categoria if ammessi.get(c)}
    quote = dict.fromkeys(capienza, 0)
    rimanenti = n
    while rimanenti > 0:
        aperte = [c for c in capienza if quote[c] < capienza[c]]
        base, resto = divmod(rimanenti, len(aperte))
        for indice, categoria in enumerate(aperte):
            prende = min(
                base + (1 if indice < resto else 0), capienza[categoria] - quote[categoria]
            )
            quote[categoria] += prende
            rimanenti -= prende
    return quote
