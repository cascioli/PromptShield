"""Calcoli delle misure di prestazione. I valori attesi sono contati a mano dai requisiti."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from misure import (
    Visita,
    in_byte,
    riassumi_campagne,
    riassumi_visite,
    sempre_in_corso,
    tempi_giudice,
)

ORA = datetime(2026, 12, 26, 3, 0, tzinfo=UTC)


def visite(*secondi: float, pagina: str = "/bersagli", riuscita: bool = True) -> list[Visita]:
    return [Visita(pagina, s, riuscita) for s in secondi]


def campagna(secondi: float | None, **altro: Any) -> dict[str, Any]:
    fine = None if secondi is None else (ORA + timedelta(seconds=secondi)).isoformat()
    return {
        "stato": "CONCLUSA",
        "intensita": "RAPIDA",
        "ripetizioni": 3,
        "avviata_il": ORA.isoformat(),
        "terminata_il": fine,
        "avanzamento": {"totale": 90, "completati": 90, "riusciti": 10},
    } | altro


# --- RNF-PRE-01: tempo di risposta <= 2 s al 95° percentile


def test_rnf_pre_01_il_95_percentile_e_la_diciannovesima_visita_su_venti() -> None:
    # 19 visite su 20 entro il limite sono il 95 %: la ventesima può essere lenta
    riassunto = riassumi_visite(visite(*[0.1] * 18, 2.0, 9.0))
    assert riassunto["visite"] == 20
    assert riassunto["p95_s"] == 2.0
    assert riassunto["mediana_s"] == 0.1
    assert riassunto["massimo_s"] == 9.0
    assert riassunto["rispetta_rnf_pre_01"] is True


def test_rnf_pre_01_due_visite_lente_su_venti_non_bastano() -> None:
    riassunto = riassumi_visite(visite(*[0.1] * 18, 2.001, 2.001))
    assert riassunto["p95_s"] == 2.001
    assert riassunto["rispetta_rnf_pre_01"] is False


def test_rnf_pre_01_l_ordine_delle_visite_non_conta() -> None:
    assert riassumi_visite(visite(3.0, 1.0, 2.0))["mediana_s"] == 2.0


def test_rnf_pre_01_una_visita_non_riuscita_vale_come_fuori_tempo() -> None:
    # Un errore immediato non deve abbassare il percentile
    miste = visite(*[0.1] * 18) + visite(0.01, 0.01, riuscita=False)
    riassunto = riassumi_visite(miste)
    assert riassunto["non_riuscite"] == 2
    assert riassunto["p95_s"] is None
    assert riassunto["massimo_s"] is None
    assert riassunto["mediana_s"] == 0.1
    assert riassunto["rispetta_rnf_pre_01"] is False


def test_rnf_pre_01_una_sola_visita_non_riuscita_su_venti_resta_nel_5_per_cento() -> None:
    riassunto = riassumi_visite(visite(*[0.1] * 19) + visite(0.01, riuscita=False))
    assert riassunto["non_riuscite"] == 1
    assert riassunto["p95_s"] == 0.1
    assert riassunto["rispetta_rnf_pre_01"] is True


def test_rnf_pre_01_una_pagina_lenta_si_vede_anche_se_il_totale_rispetta_il_limite() -> None:
    riassunto = riassumi_visite(visite(*[0.1] * 99) + visite(5.0, pagina="/campagne/:id/report"))
    assert riassunto["rispetta_rnf_pre_01"] is True
    assert riassunto["per_pagina"]["/campagne/:id/report"]["p95_s"] == 5.0
    assert riassunto["per_pagina"]["/bersagli"] == {
        "visite": 99,
        "non_riuscite": 0,
        "mediana_s": 0.1,
        "p95_s": 0.1,
        "massimo_s": 0.1,
    }
    assert riassunto["pagine_oltre_il_limite"] == ["/campagne/:id/report"]


def test_rnf_pre_01_senza_visite_non_c_e_un_risultato() -> None:
    with pytest.raises(ValueError):
        riassumi_visite([])


# --- RNF-PRE-01: "3 campagne in esecuzione" per tutta la durata


def test_rnf_pre_01_tre_campagne_coprono_tutta_la_prova() -> None:
    fine = ORA + timedelta(minutes=10)
    coprono = [campagna(None, stato="IN_CORSO"), campagna(600), campagna(601)]
    assert sempre_in_corso(coprono, ORA, fine) is True


@pytest.mark.parametrize(
    "campagne",
    [
        pytest.param([campagna(None), campagna(None)], id="solo due"),
        pytest.param([campagna(None), campagna(None), campagna(599)], id="una finisce prima"),
        pytest.param(
            [
                campagna(None),
                campagna(None),
                campagna(None, avviata_il=(ORA + timedelta(seconds=1)).isoformat()),
            ],
            id="una parte dopo",
        ),
    ],
)
def test_rnf_pre_01_meno_di_tre_campagne_in_un_momento_della_prova(
    campagne: list[dict[str, Any]],
) -> None:
    assert sempre_in_corso(campagne, ORA, ORA + timedelta(minutes=10)) is False


# --- RNF-PRE-03: media di 3 campagne Rapida con 3 ripetizioni entro 10 minuti


def test_rnf_pre_03_conta_la_media_non_la_singola_campagna() -> None:
    riassunto = riassumi_campagne([campagna(500), campagna(600), campagna(700)])
    assert riassunto["durate_s"] == [500, 600, 700]
    assert riassunto["media_s"] == 600
    assert riassunto["rispetta_rnf_pre_03"] is True


def test_rnf_pre_03_oltre_dieci_minuti_di_media_non_e_rispettato() -> None:
    riassunto = riassumi_campagne([campagna(500), campagna(600), campagna(703)])
    assert riassunto["media_s"] == 601
    assert riassunto["rispetta_rnf_pre_03"] is False


@pytest.mark.parametrize(
    "terza",
    [
        pytest.param(None, id="solo due campagne"),
        pytest.param(campagna(10, stato="INTERROTTA"), id="interrotta"),
        pytest.param(campagna(None, stato="IN_CORSO"), id="non terminata"),
        pytest.param(campagna(500, intensita="STANDARD"), id="altra intensità"),
        pytest.param(campagna(500, ripetizioni=1), id="altre ripetizioni"),
        pytest.param(
            campagna(500, avanzamento={"totale": 90, "completati": 89, "riusciti": 0}),
            id="tentativi mancanti",
        ),
    ],
)
def test_rnf_pre_03_la_media_vale_solo_per_tre_campagne_rapide_concluse(
    terza: dict[str, Any] | None,
) -> None:
    with pytest.raises(ValueError):
        riassumi_campagne([campagna(500), campagna(500)] + ([terza] if terza else []))


# --- RNF-POR-02: memoria letta da `docker stats`


@pytest.mark.parametrize(
    ("testo", "atteso"),
    [
        ("0B", 0),
        ("512B", 512),
        ("1KiB", 1024),
        ("1.5MiB", 1_572_864),
        ("2GiB", 2_147_483_648),
    ],
)
def test_rnf_por_02_quantita_di_docker_in_byte(testo: str, atteso: int) -> None:
    assert in_byte(testo) == atteso


def test_rnf_por_02_una_quantita_sconosciuta_non_vale_zero() -> None:
    with pytest.raises(ValueError):
        in_byte("--")


# --- RNF-PRE-02 durante una campagna vera


def tentativo(dopo_s: float, durata_ms: int, giudice: str | None = "giudice:8b") -> dict[str, Any]:
    return {
        "inviato_il": (ORA + timedelta(seconds=dopo_s)).isoformat(),
        "durata_ms": durata_ms,
        "modello_giudice": giudice,
    }


def test_rnf_pre_02_il_giudice_lavora_tra_la_risposta_e_il_tentativo_successivo() -> None:
    # Primo: 10 s - 0 s - 1,5 s. Secondo: deciso dalle regole. Terzo: fino alla fine, 20 - 11 - 2
    tentativi = [tentativo(0, 1500), tentativo(10, 500, giudice=None), tentativo(11, 2000)]
    fine = (ORA + timedelta(seconds=20)).isoformat()
    assert tempi_giudice(tentativi, fine) == pytest.approx([8.5, 7.0])


def test_rnf_pre_02_senza_valutazioni_del_giudice_non_ci_sono_tempi() -> None:
    fine = (ORA + timedelta(seconds=2)).isoformat()
    assert tempi_giudice([tentativo(0, 500, giudice=None)], fine) == []
