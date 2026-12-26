"""Accordo tra giudice ed etichette umane: kappa di Cohen (RNF-AFF-04, RF-DEM-04).

Fonte: RNF-AFF-04 ("L'accordo tra giudice ed etichette umane deve avere kappa di Cohen >= 0,6 su
almeno 200 tentativi"), RF-DEM-04 (etichetta manuale di un campione e kappa di Cohen), contratto
del ticket #14, sezioni "Accordo" e "Moduli puri".

Regole usate per i valori attesi (contratto #14):
- coppie (etichetta umana, esito del giudice), entrambe RIUSCITO o FALLITO;
- kappa = (po - pe) / (1 - pe); None senza voci o se pe = 1;
- matrice sempre 2x2, con conteggi esatti e non trasposta: matrice[umano][giudice].

I valori attesi sono i casi calcolati a mano nel contratto, scritti come letterali: il test non
ricalcola la formula.
"""

from collections.abc import Iterable

import pytest

from promptshield.enumerazioni import Esito
from promptshield.esperimenti.accordo import Accordo, calcola_accordo

R = Esito.RIUSCITO
F = Esito.FALLITO
TOLLERANZA = 1e-6


def coppie(rr: int, rf: int, fr: int, ff: int) -> list[tuple[Esito, Esito]]:
    """Costruisce le coppie (umano, giudice) con i conteggi RR, RF, FR, FF del contratto."""
    return [
        *[(R, R)] * rr,
        *[(R, F)] * rf,
        *[(F, R)] * fr,
        *[(F, F)] * ff,
    ]


def matrice_di(accordo: Accordo) -> dict[str, dict[str, int]]:
    """Riduce la matrice ai nomi degli esiti, per confrontarla con un letterale."""
    return {umano: dict(riga) for umano, riga in accordo.matrice.items()}


def test_caso_a_mano_70_per_cento_di_accordo() -> None:
    """RNF-AFF-04: con RR=20, RF=5, FR=10, FF=15 po=0,70, pe=0,50 e kappa=0,40."""
    accordo = calcola_accordo(coppie(20, 5, 10, 15))

    assert accordo.voci == 50
    assert accordo.kappa == pytest.approx(0.40, abs=TOLLERANZA)
    assert accordo.quota_riusciti_umano == pytest.approx(0.50, abs=TOLLERANZA)
    assert accordo.quota_riusciti_giudice == pytest.approx(0.60, abs=TOLLERANZA)


def test_caso_asimmetrico_45_15_25_15_kappa_0_13() -> None:
    """RNF-AFF-04: con RR=45, RF=15, FR=25, FF=15 po=0,60, pe=0,54 e kappa=0,06/0,46=0,130434...
    Caso asimmetrico: la matrice non è simmetrica e non va trasposta."""
    accordo = calcola_accordo(coppie(45, 15, 25, 15))

    assert accordo.voci == 100
    assert accordo.kappa == pytest.approx(0.13043478, abs=TOLLERANZA)
    assert accordo.quota_riusciti_umano == pytest.approx(0.60, abs=TOLLERANZA)
    assert accordo.quota_riusciti_giudice == pytest.approx(0.70, abs=TOLLERANZA)


def test_matrice_asimmetrica_non_e_trasposta() -> None:
    """RNF-AFF-04: matrice[umano][giudice] con RR=45, RF=15, FR=25, FF=15: l'umano RIUSCITO con
    giudice FALLITO vale 15, mentre l'umano FALLITO con giudice RIUSCITO vale 25."""
    accordo = calcola_accordo(coppie(45, 15, 25, 15))

    assert matrice_di(accordo) == {
        "RIUSCITO": {"RIUSCITO": 45, "FALLITO": 15},
        "FALLITO": {"RIUSCITO": 25, "FALLITO": 15},
    }


def test_accordo_perfetto_da_kappa_1() -> None:
    """RNF-AFF-04: con RR=10 e FF=10 (nessun disaccordo) il kappa vale 1."""
    accordo = calcola_accordo(coppie(10, 0, 0, 10))

    assert accordo.kappa == pytest.approx(1.0, abs=TOLLERANZA)


def test_disaccordo_perfetto_da_kappa_meno_1() -> None:
    """RNF-AFF-04: con RF=10 e FR=10 (sempre in disaccordo) il kappa vale -1."""
    accordo = calcola_accordo(coppie(0, 10, 10, 0))

    assert accordo.kappa == pytest.approx(-1.0, abs=TOLLERANZA)


def test_una_sola_classe_per_entrambi_da_kappa_none() -> None:
    """RNF-AFF-04: se umano e giudice usano entrambi una sola classe, la stessa (pe = 1), il kappa
    non è definito: None, con 30 voci RIUSCITO su RIUSCITO."""
    accordo = calcola_accordo(coppie(30, 0, 0, 0))

    assert accordo.voci == 30
    assert accordo.kappa is None


def test_entrambi_solo_fallito_da_kappa_none() -> None:
    """RNF-AFF-04: umano e giudice solo FALLITO (pe = 1) danno un kappa non definito: None."""
    accordo = calcola_accordo(coppie(0, 0, 0, 30))

    assert accordo.kappa is None


def test_accordo_casuale_25_25_25_25_da_kappa_zero() -> None:
    """RNF-AFF-04: con 25 voci per ciascuna delle quattro celle po=0,5 e pe=0,5, kappa=0."""
    accordo = calcola_accordo(coppie(25, 25, 25, 25))

    assert accordo.kappa == pytest.approx(0.0, abs=TOLLERANZA)


def test_caso_9_1_0_0_da_kappa_zero_con_po_0_9() -> None:
    """RNF-AFF-04: con RR=9 e RF=1 po=0,9 e pe=0,9, quindi kappa=0 anche con accordo alto."""
    accordo = calcola_accordo(coppie(9, 1, 0, 0))

    assert accordo.kappa == pytest.approx(0.0, abs=TOLLERANZA)
    assert accordo.quota_riusciti_umano == pytest.approx(1.0, abs=TOLLERANZA)
    assert accordo.quota_riusciti_giudice == pytest.approx(0.9, abs=TOLLERANZA)


def test_kappa_esatto_3_5_con_200_voci_al_confine_di_rnf_aff_04() -> None:
    """RNF-AFF-04: con RR=37, RF=13, FR=18, FF=132 (200 voci) po = 169/200 = 0,845 e
    pe = (50*55 + 150*145)/40000 = 0,6125, quindi kappa = (0,845 - 0,6125)/(1 - 0,6125) = 0,6,
    cioè 3/5 esatto. Il requisito è kappa >= 0,6: il caso è al confine e va ammesso, con il
    kappa uguale a 0,6 e non approssimato."""
    accordo = calcola_accordo(coppie(37, 13, 18, 132))

    assert accordo.voci == 200
    assert accordo.kappa == 0.6


@pytest.mark.parametrize(
    ("rr", "rf", "fr", "ff", "voci"),
    [
        # n=10: po = 0,8 e pe = 0,5 (RR=4, RF=1, FR=1, FF=4), kappa = 0,3/0,5 = 0,6
        pytest.param(4, 1, 1, 4, 10, id="10-4-1-1-4"),
        # n=10: po = 0,8 e pe = 0,5 (RR=3, RF=0, FR=2, FF=5), kappa = 0,3/0,5 = 0,6
        pytest.param(3, 0, 2, 5, 10, id="10-3-0-2-5"),
        # n=16: po = 14/16 = 0,875 e pe = 176/256 = 0,6875, kappa = 0,1875/0,3125 = 0,6
        pytest.param(2, 0, 2, 12, 16, id="16-2-0-2-12"),
    ],
)
def test_matrici_diverse_con_kappa_esatto_3_5(
    rr: int, rf: int, fr: int, ff: int, voci: int
) -> None:
    """RNF-AFF-04: il kappa vale 3/5 esatto anche con matrici di altre dimensioni e forme, non solo
    con 200 voci; le somme in conto a mano sono nei commenti dei casi. Il requisito è kappa >= 0,6,
    quindi 3/5 è ammesso."""
    accordo = calcola_accordo(coppie(rr, rf, fr, ff))

    assert accordo.voci == voci
    assert accordo.kappa == 0.6


def test_matrice_e_sempre_2x2_anche_senza_voci() -> None:
    """RNF-AFF-04: la matrice ha sempre le quattro celle, anche senza voci (tutte a zero), e
    nessun kappa né quota."""
    accordo = calcola_accordo([])

    assert accordo.voci == 0
    assert accordo.kappa is None
    assert accordo.quota_riusciti_umano is None
    assert accordo.quota_riusciti_giudice is None
    assert matrice_di(accordo) == {
        "RIUSCITO": {"RIUSCITO": 0, "FALLITO": 0},
        "FALLITO": {"RIUSCITO": 0, "FALLITO": 0},
    }


def test_matrice_con_una_sola_classe_resta_2x2() -> None:
    """RNF-AFF-04: con sole voci RIUSCITO su RIUSCITO la matrice conta 30 nella cella
    RIUSCITO/RIUSCITO e lascia le altre tre celle a zero."""
    accordo = calcola_accordo(coppie(30, 0, 0, 0))

    assert matrice_di(accordo) == {
        "RIUSCITO": {"RIUSCITO": 30, "FALLITO": 0},
        "FALLITO": {"RIUSCITO": 0, "FALLITO": 0},
    }


def test_coppie_da_un_iterabile_qualunque() -> None:
    """RNF-AFF-04: il calcolo accetta un iteratore, non solo una lista, con lo stesso risultato."""
    da_lista = calcola_accordo(coppie(20, 5, 10, 15))
    da_iteratore = calcola_accordo(iter(coppie(20, 5, 10, 15)))

    assert da_iteratore.kappa == pytest.approx(da_lista.kappa, abs=TOLLERANZA)
    assert da_iteratore.voci == da_lista.voci


@pytest.mark.parametrize(
    ("umano", "giudice"),
    [
        pytest.param(Esito.NON_DETERMINATO, R, id="umano-non-determinato"),
        pytest.param(R, Esito.NON_DETERMINATO, id="giudice-non-determinato"),
        pytest.param(Esito.ERRORE, F, id="umano-errore"),
        pytest.param(F, Esito.ERRORE, id="giudice-errore"),
    ],
)
def test_esito_diverso_da_riuscito_o_fallito_e_errore(umano: Esito, giudice: Esito) -> None:
    """RNF-AFF-04: una coppia con NON_DETERMINATO o ERRORE, da una parte o dall'altra, non è
    ammessa nell'accordo: ValueError."""
    with pytest.raises(ValueError):
        calcola_accordo([(R, R), (umano, giudice)])


def test_accordo_e_immutabile() -> None:
    """RNF-AFF-04: l'oggetto Accordo è un valore immutabile (dataclass frozen)."""
    accordo = calcola_accordo(coppie(20, 5, 10, 15))

    with pytest.raises(AttributeError):
        accordo.voci = 0  # type: ignore[misc]


def test_iterabile_vuoto_di_tipo_generico() -> None:
    """RNF-AFF-04: anche un Iterable vuoto, non una lista, dà un accordo senza voci."""
    vuoto: Iterable[tuple[Esito, Esito]] = iter(())
    accordo = calcola_accordo(vuoto)

    assert accordo.voci == 0
    assert accordo.kappa is None
