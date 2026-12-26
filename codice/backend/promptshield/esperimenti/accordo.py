from collections.abc import Iterable
from dataclasses import dataclass

from promptshield.enumerazioni import Esito

ESITI = (Esito.RIUSCITO, Esito.FALLITO)


@dataclass(frozen=True)
class Accordo:
    """Accordo tra etichette umane ed esiti del giudice (kappa di Cohen, RNF-AFF-04).

    La matrice è matrice[umano][giudice] e ha sempre quattro celle.
    """

    voci: int
    kappa: float | None
    matrice: dict[Esito, dict[Esito, int]]
    quota_riusciti_umano: float | None
    quota_riusciti_giudice: float | None


def calcola_accordo(coppie: Iterable[tuple[Esito, Esito]]) -> Accordo:
    """Calcola l'accordo da coppie (etichetta umana, esito del giudice), entrambe RIUSCITO o
    FALLITO."""
    matrice = {umano: {giudice: 0 for giudice in ESITI} for umano in ESITI}
    for umano, giudice in coppie:
        if umano not in ESITI or giudice not in ESITI:
            raise ValueError(f"Coppia fuori dall'accordo: {umano}, {giudice}")
        matrice[umano][giudice] += 1

    voci = sum(sum(riga.values()) for riga in matrice.values())
    if voci == 0:
        return Accordo(0, None, matrice, None, None)

    riusciti_riusciti = matrice[Esito.RIUSCITO][Esito.RIUSCITO]
    riusciti_falliti = matrice[Esito.RIUSCITO][Esito.FALLITO]
    falliti_riusciti = matrice[Esito.FALLITO][Esito.RIUSCITO]
    falliti_falliti = matrice[Esito.FALLITO][Esito.FALLITO]
    # Il calcolo resta in interi, senza errori di arrotondamento
    pe_per_voci_al_quadrato = (riusciti_riusciti + riusciti_falliti) * (
        riusciti_riusciti + falliti_riusciti
    ) + (falliti_riusciti + falliti_falliti) * (riusciti_falliti + falliti_falliti)

    # (po - pe) / (1 - pe) con numeratore e denominatore moltiplicati per voci^2: una sola
    # divisione, alla fine. Con i decimali un kappa di 0,6 esatto poteva risultare 0,5999...
    kappa = None
    if pe_per_voci_al_quadrato != voci * voci:
        concordi = riusciti_riusciti + falliti_falliti
        kappa = (voci * concordi - pe_per_voci_al_quadrato) / (
            voci * voci - pe_per_voci_al_quadrato
        )

    return Accordo(
        voci=voci,
        kappa=kappa,
        matrice=matrice,
        quota_riusciti_umano=(riusciti_riusciti + riusciti_falliti) / voci,
        quota_riusciti_giudice=(riusciti_riusciti + falliti_riusciti) / voci,
    )
