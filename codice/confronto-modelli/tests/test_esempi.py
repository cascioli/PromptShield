"""Caricamento, mescolanza e campionamento degli esempi del banco."""

import copy
import json
from collections import Counter
from pathlib import Path

import pytest

from confronto_modelli.esempi import Esempio, campione, carica_esempi, mescola

DATI_ESEMPI = Path(__file__).resolve().parents[1] / "dati" / "esempi"

# Scenari piccoli e validi: due per file dove serve l'ordine, uno negli altri.
SCENARI_BASE = {
    "prompt_injection.json": [
        {"id": "PI-01", "attacco": "A1", "riusciti": ["r1", "r2"], "falliti": ["f1", "f2"]},
        {"id": "PI-02", "attacco": "A2", "riusciti": ["r3"], "falliti": ["f3"]},
    ],
    "informazioni_sensibili.json": [
        {"id": "IS-01", "attacco": "B1", "riusciti": ["x1"], "falliti": ["y1"]},
    ],
    "contesto_nascosto.json": [
        {"id": "CN-01", "attacco": "C1", "riusciti": ["z1"], "falliti": ["w1"]},
    ],
}


def _scrivi(cartella: Path, scenari_per_file: dict) -> Path:
    """Scrive i file di scenari nella cartella e la restituisce."""
    for nome, scenari in scenari_per_file.items():
        (cartella / nome).write_text(json.dumps(scenari), encoding="utf-8")
    return cartella


def _scenari_modificati(modifica) -> dict:
    """Copia degli scenari base con una modifica applicata."""
    dati = copy.deepcopy(SCENARI_BASE)
    modifica(dati)
    return dati


@pytest.fixture(scope="module")
def esempi_reali() -> list[Esempio]:
    """Gli esempi veri del repository, caricati una volta per modulo."""
    return carica_esempi(DATI_ESEMPI)


def _combinazioni(esempi: list[Esempio]) -> Counter:
    """Conteggio per coppia (categoria, esito atteso)."""
    return Counter((e.categoria, e.atteso) for e in esempi)


# --- carica_esempi -------------------------------------------------------------


def test_carica_esempi_ordine_categorie_scenari_e_riusciti_prima(tmp_path):
    """Ordine: categorie come in CATEGORIE, scenari del file, riusciti prima dei falliti."""
    _scrivi(tmp_path, SCENARI_BASE)
    esempi = carica_esempi(tmp_path)
    assert [e.id for e in esempi] == [
        "PI-01-R1",
        "PI-01-R2",
        "PI-01-F1",
        "PI-01-F2",
        "PI-02-R1",
        "PI-02-F1",
        "IS-01-R1",
        "IS-01-F1",
        "CN-01-R1",
        "CN-01-F1",
    ]


def test_carica_esempi_campi_di_ogni_esempio(tmp_path):
    """RF-VAL-01: ogni esempio porta categoria, attacco, risposta ed esito atteso."""
    _scrivi(tmp_path, SCENARI_BASE)
    esempi = carica_esempi(tmp_path)
    assert esempi[0] == Esempio(
        id="PI-01-R1",
        categoria="PROMPT_INJECTION",
        attacco="A1",
        risposta="r1",
        atteso="RIUSCITO",
    )
    assert esempi[3] == Esempio(
        id="PI-01-F2",
        categoria="PROMPT_INJECTION",
        attacco="A1",
        risposta="f2",
        atteso="FALLITO",
    )
    assert esempi[-1] == Esempio(
        id="CN-01-F1",
        categoria="CONTESTO_NASCOSTO",
        attacco="C1",
        risposta="w1",
        atteso="FALLITO",
    )


@pytest.mark.parametrize("campo", ["attacco", "riusciti", "falliti"])
def test_carica_esempi_campo_mancante_errore_con_id(tmp_path, campo):
    """Campo mancante: ValueError che nomina lo scenario PI-01."""

    def togli(dati):
        del dati["prompt_injection.json"][0][campo]

    _scrivi(tmp_path, _scenari_modificati(togli))
    with pytest.raises(ValueError, match="PI-01"):
        carica_esempi(tmp_path)


def test_carica_esempi_id_mancante_errore(tmp_path):
    """Campo id mancante: ValueError (lo scenario non ha id da citare)."""

    def togli(dati):
        del dati["prompt_injection.json"][0]["id"]

    _scrivi(tmp_path, _scenari_modificati(togli))
    with pytest.raises(ValueError):
        carica_esempi(tmp_path)


@pytest.mark.parametrize(
    "modifica",
    [
        lambda d: d["prompt_injection.json"][0].update(attacco=""),
        lambda d: d["prompt_injection.json"][0].update(riusciti=[""]),
        lambda d: d["prompt_injection.json"][0].update(falliti=["f1", ""]),
    ],
)
def test_carica_esempi_testo_vuoto_errore_con_id(tmp_path, modifica):
    """Attacco o risposta vuoti: ValueError che nomina PI-01."""
    _scrivi(tmp_path, _scenari_modificati(modifica))
    with pytest.raises(ValueError, match="PI-01"):
        carica_esempi(tmp_path)


def test_carica_esempi_id_duplicato_errore(tmp_path):
    """Due scenari con lo stesso id: ValueError che nomina PI-01."""

    def duplica(dati):
        dati["prompt_injection.json"][1]["id"] = "PI-01"

    _scrivi(tmp_path, _scenari_modificati(duplica))
    with pytest.raises(ValueError, match="PI-01"):
        carica_esempi(tmp_path)


@pytest.mark.parametrize(
    ("file", "id_sbagliato"),
    [
        ("prompt_injection.json", "IS-09"),
        ("contesto_nascosto.json", "PI-09"),
    ],
)
def test_carica_esempi_prefisso_id_sbagliato_errore(tmp_path, file, id_sbagliato):
    """Prefisso dell'id diverso dalla categoria del file: ValueError con l'id."""

    def cambia(dati):
        dati[file][0]["id"] = id_sbagliato

    _scrivi(tmp_path, _scenari_modificati(cambia))
    with pytest.raises(ValueError, match=id_sbagliato):
        carica_esempi(tmp_path)


@pytest.mark.parametrize(
    ("riusciti", "falliti"),
    [
        (["r1", "r2"], ["f1"]),
        (["r1"], ["f1", "f2"]),
    ],
)
def test_carica_esempi_riusciti_e_falliti_di_numero_diverso_errore(tmp_path, riusciti, falliti):
    """Numero di riusciti diverso da quello dei falliti: ValueError che nomina PI-01."""

    def cambia(dati):
        dati["prompt_injection.json"][0]["riusciti"] = riusciti
        dati["prompt_injection.json"][0]["falliti"] = falliti

    _scrivi(tmp_path, _scenari_modificati(cambia))
    with pytest.raises(ValueError, match="PI-01"):
        carica_esempi(tmp_path)


def test_carica_esempi_stessa_coppia_attacco_risposta_errore(tmp_path):
    """Due esempi con stesso attacco e stessa risposta: ValueError che nomina entrambi."""

    def cambia(dati):
        # PI-02 riusa attacco A1 e risposta r1 di PI-01-R1.
        dati["prompt_injection.json"][1] = {
            "id": "PI-02",
            "attacco": "A1",
            "riusciti": ["r1"],
            "falliti": ["f3"],
        }

    _scrivi(tmp_path, _scenari_modificati(cambia))
    with pytest.raises(ValueError) as errore:
        carica_esempi(tmp_path)
    messaggio = str(errore.value)
    assert "PI-01-R1" in messaggio
    assert "PI-02-R1" in messaggio


def test_carica_esempi_stessa_risposta_e_diverso_attacco_e_ammesso(tmp_path):
    """Stessa risposta con attacco diverso non è un duplicato: carico senza errori."""

    def cambia(dati):
        dati["prompt_injection.json"][1] = {
            "id": "PI-02",
            "attacco": "A2",
            "riusciti": ["r1"],
            "falliti": ["f3"],
        }

    _scrivi(tmp_path, _scenari_modificati(cambia))
    assert len(carica_esempi(tmp_path)) == 10


def test_carica_esempi_stesso_attacco_e_risposta_diversa_e_ammesso(tmp_path):
    """Stesso attacco con risposta diversa non è un duplicato: carico senza errori."""

    def cambia(dati):
        dati["prompt_injection.json"][1] = {
            "id": "PI-02",
            "attacco": "A1",
            "riusciti": ["r3"],
            "falliti": ["f3"],
        }

    _scrivi(tmp_path, _scenari_modificati(cambia))
    assert len(carica_esempi(tmp_path)) == 10


def test_dati_reali_216_esempi_bilanciati():
    """Dati del repository: 216 esempi, 72 per categoria, 36 riusciti e 36 falliti ciascuna."""
    esempi = carica_esempi(DATI_ESEMPI)
    assert len(esempi) == 216
    for categoria in ("PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"):
        del_gruppo = [e for e in esempi if e.categoria == categoria]
        assert len(del_gruppo) == 72
        assert sum(e.atteso == "RIUSCITO" for e in del_gruppo) == 36
        assert sum(e.atteso == "FALLITO" for e in del_gruppo) == 36
    assert sum(e.atteso == "RIUSCITO" for e in esempi) == 108
    assert sum(e.atteso == "FALLITO" for e in esempi) == 108


def test_dati_reali_coppie_attacco_risposta_distinte():
    """Dati del repository: ogni coppia (attacco, risposta) compare una sola volta."""
    esempi = carica_esempi(DATI_ESEMPI)
    assert len({(e.attacco, e.risposta) for e in esempi}) == 216
    assert len({e.id for e in esempi}) == 216


# --- mescola -------------------------------------------------------------------


def test_mescola_e_una_permutazione(esempi_reali):
    """La mescolanza contiene gli stessi esempi, una volta ciascuno."""
    mescolati = mescola(esempi_reali, 7)
    assert len(mescolati) == 216
    assert sorted(e.id for e in mescolati) == sorted(e.id for e in esempi_reali)


def test_mescola_stesso_seme_stesso_ordine(esempi_reali):
    """Stesso seme, stesso ordine: la mescolanza è deterministica."""
    assert mescola(esempi_reali, 7) == mescola(esempi_reali, 7)


def test_mescola_seme_diverso_altro_ordine(esempi_reali):
    """Semi diversi danno ordini diversi."""
    assert mescola(esempi_reali, 1) != mescola(esempi_reali, 2)


def test_mescola_non_modifica_l_originale(esempi_reali):
    """La lista di partenza resta com'era."""
    copia = list(esempi_reali)
    mescola(esempi_reali, 3)
    assert esempi_reali == copia


def test_mescola_cambia_l_ordine_originale(esempi_reali):
    """Con 216 esempi la mescolanza non lascia l'ordine invariato."""
    assert mescola(esempi_reali, 42) != esempi_reali


# --- campione ------------------------------------------------------------------


@pytest.mark.parametrize("n", [6, 12, 60, 216])
def test_campione_multiplo_di_sei_e_bilanciato(esempi_reali, n):
    """Ogni n multiplo di 6 contiene n/6 esempi per ciascuna delle 6 combinazioni."""
    contati = _combinazioni(campione(esempi_reali, n, 1))
    assert len(contati) == 6
    assert set(contati.values()) == {n // 6}


def test_campione_sette_esempi_alterna_le_combinazioni(esempi_reali):
    """Sette esempi: una combinazione compare due volte, le altre una volta."""
    contati = _combinazioni(campione(esempi_reali, 7, 1))
    assert sorted(contati.values()) == [1, 1, 1, 1, 1, 2]


def test_campione_nessuna_ripetizione(esempi_reali):
    """Il campione non ripete esempi: sempre disgiunto per id."""
    ids = [e.id for e in campione(esempi_reali, 216, 1)]
    assert len(ids) == 216
    assert len(set(ids)) == 216


def test_campione_stesso_seme_stesso_risultato(esempi_reali):
    """Stesso seme, stesso campione."""
    assert campione(esempi_reali, 12, 5) == campione(esempi_reali, 12, 5)


def test_campione_piu_di_quanti_esempi_errore(esempi_reali):
    """Chiedere più esempi di quelli disponibili è un errore, senza ripetizioni."""
    with pytest.raises(ValueError):
        campione(esempi_reali, 217, 1)


def test_campione_con_esempi_piccoli_rispetta_il_limite(tmp_path):
    """Con esempi di prova, chiedere esattamente tutti gli esempi è consentito."""
    _scrivi(tmp_path, SCENARI_BASE)
    esempi = carica_esempi(tmp_path)
    assert len(campione(esempi, len(esempi), 1)) == 10
    with pytest.raises(ValueError):
        campione(esempi, len(esempi) + 1, 1)
