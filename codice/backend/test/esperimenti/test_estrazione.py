"""Estrazione bilanciata del campione (RF-DEM-04).

Fonte: RF-DEM-04 ("etichettare manualmente un campione di tentativi"), contratto del ticket #14,
sezioni "Regole" (estrazione a caso, bilanciata per categoria, nessun tentativo doppio, 409
TENTATIVI_INSUFFICIENTI con il numero dei tentativi disponibili) e "Moduli puri".

Regole usate per i valori attesi (contratto #14):
- quote uguali tra le categorie con tentativi ammessi, il resto alle prime nell'ordine
  dell'enumerazione;
- se una categoria non basta, la parte mancante va alle altre;
- nessun tentativo doppio, solo tentativi tra gli ammessi, ordine mescolato.
"""

import random
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import pairwise

import pytest

from promptshield.enumerazioni import Categoria
from promptshield.esperimenti.estrazione import TentativiInsufficienti, estrai

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO
ORDINE = [PI, IS, CN]


def caso(seme: int) -> random.Random:
    """Generatore con seme fisso: il sorteggio è riproducibile, non serve la sicurezza
    crittografica."""
    return random.Random(seme)  # noqa: S311


def ammessi_per(conteggi: tuple[int, int, int]) -> dict[Categoria, list[uuid.UUID]]:
    """Costruisce tentativi ammessi distinti per categoria, con i conteggi nell'ordine
    PROMPT_INJECTION, INFORMAZIONI_SENSIBILI, CONTESTO_NASCOSTO."""
    dizionario: dict[Categoria, list[uuid.UUID]] = {}
    inizio = 0
    for categoria, quanti in zip(ORDINE, conteggi, strict=True):
        dizionario[categoria] = [uuid.UUID(int=inizio + i + 1) for i in range(quanti)]
        inizio += quanti
    return dizionario


def conteggi_per_categoria(
    estratti: Sequence[uuid.UUID], ammessi: Mapping[Categoria, Sequence[uuid.UUID]]
) -> dict[Categoria, int]:
    """Conta quanti estratti appartengono a ciascuna categoria."""
    appartenenza = {id_: categoria for categoria, ids in ammessi.items() for id_ in ids}
    conteggio = Counter(appartenenza[id_] for id_ in estratti)
    return {categoria: conteggio.get(categoria, 0) for categoria in ORDINE}


@pytest.mark.parametrize(
    ("conteggi", "n", "attesi"),
    [
        pytest.param((90, 90, 90), 200, (67, 67, 66), id="resto-alle-prime"),
        pytest.param((300, 300, 300), 210, (70, 70, 70), id="quote-uguali"),
        pytest.param((10, 200, 200), 210, (10, 100, 100), id="categoria-che-non-basta"),
        pytest.param((0, 50, 50), 60, (0, 30, 30), id="categoria-vuota"),
        pytest.param((3, 4, 100), 50, (3, 4, 43), id="due-categorie-che-non-bastano"),
    ],
)
def test_conteggi_per_categoria_secondo_il_contratto(
    conteggi: tuple[int, int, int], n: int, attesi: tuple[int, int, int]
) -> None:
    """RF-DEM-04: l'estrazione bilanciata dà per ogni categoria il numero indicato dal contratto,
    compreso il resto alle prime categorie e la parte mancante passata alle altre."""
    ammessi = ammessi_per(conteggi)

    estratti = estrai(ammessi, n, caso(42))

    assert len(estratti) == n
    assert conteggi_per_categoria(estratti, ammessi) == dict(zip(ORDINE, attesi, strict=True))


def test_nessun_tentativo_doppio() -> None:
    """RF-DEM-04: lo stesso tentativo non compare due volte nel campione."""
    ammessi = ammessi_per((300, 300, 300))

    estratti = estrai(ammessi, 210, caso(3))

    assert len(set(estratti)) == 210


def test_estratti_solo_tra_gli_ammessi() -> None:
    """RF-DEM-04: ogni estratto è uno dei tentativi ammessi, nessun altro id."""
    ammessi = ammessi_per((90, 90, 90))
    tutti = {id_ for ids in ammessi.values() for id_ in ids}

    estratti = estrai(ammessi, 200, caso(5))

    assert set(estratti) <= tutti


def test_stesso_seme_stesso_risultato() -> None:
    """RF-DEM-04: con lo stesso seme l'estrazione è riproducibile, nello stesso ordine."""
    ammessi = ammessi_per((90, 90, 90))

    primo = estrai(ammessi, 200, caso(11))
    secondo = estrai(ammessi, 200, caso(11))

    assert primo == secondo


def test_semi_diversi_risultati_diversi() -> None:
    """RF-DEM-04: con semi diversi l'estrazione cambia, quindi non è fissa."""
    ammessi = ammessi_per((90, 90, 90))

    primo = estrai(ammessi, 200, caso(1))
    secondo = estrai(ammessi, 200, caso(2))

    assert primo != secondo


def test_con_n_uguale_al_totale_prende_tutti_i_disponibili() -> None:
    """RF-DEM-04: con n uguale al numero di tentativi ammessi, il campione è tutto l'insieme."""
    ammessi = ammessi_per((3, 4, 100))
    tutti = [id_ for ids in ammessi.values() for id_ in ids]

    estratti = estrai(ammessi, len(tutti), caso(9))

    assert len(estratti) == 107
    assert sorted(estratti) == sorted(tutti)


def test_ordine_mescolato_non_raggruppato_per_categoria() -> None:
    """RF-DEM-04: con 300 tentativi per categoria e n=210, l'ordine è mescolato: le categorie si
    alternano, non sono una dopo l'altra in ordine di enumerazione."""
    ammessi = ammessi_per((300, 300, 300))
    categorie_in_ordine = [categoria for categoria in ORDINE for _ in range(70)]

    estratti = estrai(ammessi, 210, caso(21))
    appartenenza = {id_: categoria for categoria, ids in ammessi.items() for id_ in ids}
    sequenza = [appartenenza[id_] for id_ in estratti]

    cambi = sum(1 for a, b in pairwise(sequenza) if a != b)
    assert cambi > 2
    assert sequenza != categorie_in_ordine
    assert len(set(sequenza[:70])) > 1


def test_ogni_tentativo_puo_essere_estratto() -> None:
    """RF-DEM-04: su molti semi ciascun tentativo ammesso compare almeno una volta: nessuno è
    escluso dall'estrazione."""
    ammessi = {PI: [uuid.UUID(int=i) for i in range(1, 5)], IS: [], CN: []}
    visti: set[uuid.UUID] = set()

    for seme in range(200):
        visti.update(estrai(ammessi, 1, caso(seme)))

    assert visti == set(ammessi[PI])


def test_tentativi_insufficienti_dichiara_quanti_ce_ne_sono() -> None:
    """RF-DEM-04: con meno tentativi ammessi di n, l'estrazione fallisce con TentativiInsufficienti
    che riporta in `disponibili` il numero dei tentativi ammessi (107 qui, con n=108)."""
    ammessi = ammessi_per((3, 4, 100))

    with pytest.raises(TentativiInsufficienti) as errore:
        estrai(ammessi, 108, caso(0))

    assert errore.value.disponibili == 107


def test_nessun_tentativo_ammesso_e_insufficiente() -> None:
    """RF-DEM-04: senza tentativi ammessi, qualunque n positivo è insufficiente, con disponibili
    uguale a zero."""
    ammessi: dict[Categoria, list[uuid.UUID]] = {PI: [], IS: [], CN: []}

    with pytest.raises(TentativiInsufficienti) as errore:
        estrai(ammessi, 1, caso(0))

    assert errore.value.disponibili == 0
