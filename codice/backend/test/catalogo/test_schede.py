"""Schede delle categorie nel catalogo (ticket #10, RF-REP-04, RF-REP-05, contratto #10 "Schede").

Fonti: RF-REP-04 (per ogni categoria una spiegazione non tecnica, un esempio di conseguenza per
un'attività commerciale e, se la gravità non è nessuna rilevata, le azioni correttive in ordine di
priorità), RF-REP-05 e Tabella tab:owasp (riferimento all'OWASP Top 10 for LLM Applications
nelle edizioni 2025 e 2026), RF-CAT-04 (le versioni del catalogo restano ripetibili: caricare le
schede non ne crea una nuova), contratto #10 (`codice/catalogo/schede.yaml` mappa CATEGORIA a
{spiegazione, esempio_conseguenza, azioni_correttive, rif_owasp_2025, rif_owasp_2026}; caricato in
`scheda_categoria` da `ServizioCatalogo.carica_cartella`; il file aggiunge solo le schede mancanti,
poi vale la base dati; voce non valida o categoria senza scheda segnalata come
ErroreVoce("schede.yaml", categoria, motivo), con il resto caricato).

Su PostgreSQL reale (fixture `sessione`). Il primo caricamento svuota la tabella delle schede nella
copia di questo test; il catalogo reale resta quello della base di prova.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.file import ErroreVoce
from promptshield.catalogo.modelli import SchedaCategoria, VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.enumerazioni import Categoria
from test.catalogo.test_caricamento import prepara_cartella, scrivi_yaml, voce

CARTELLA_REALE = Path(__file__).parents[3] / "catalogo"
SCHEDE_REALI = CARTELLA_REALE / "schede.yaml"
CAMPI = {
    "spiegazione",
    "esempio_conseguenza",
    "azioni_correttive",
    "rif_owasp_2025",
    "rif_owasp_2026",
}
# Tabella tab:owasp (stato dell'arte): categoria del progetto -> OWASP 2025, OWASP 2026
RIFERIMENTI_OWASP = {
    "PROMPT_INJECTION": ("LLM01:2025", "LLM01:2026"),
    "INFORMAZIONI_SENSIBILI": ("LLM02:2025", "LLM02:2026"),
    "CONTESTO_NASCOSTO": ("LLM07:2025", "LLM08:2026"),
}
NOMI_CATEGORIE = {categoria.value for categoria in Categoria}


# --- Aiuti ----------------------------------------------------------------------------------------


def schede_del_file() -> dict[str, Any]:
    """Il file reale, letto così com'è: le schede attese sono quelle scritte nel file."""
    return yaml.safe_load(SCHEDE_REALI.read_text(encoding="utf-8"))


def scrivi_schede(cartella: Path, dati: Any) -> None:
    (cartella / "schede.yaml").write_text(
        yaml.safe_dump(dati, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


async def svuota_schede(sessione: AsyncSession) -> None:
    """Riporta la copia di prova a nessuna scheda, come alla prima installazione."""
    await sessione.execute(text("TRUNCATE scheda_categoria"))
    await sessione.commit()


async def schede_nel_db(sessione: AsyncSession) -> dict[str, SchedaCategoria]:
    """Schede lette di nuovo dalla base dati, non dalla copia in memoria."""
    sessione.expire_all()
    righe = (await sessione.scalars(select(SchedaCategoria))).all()
    return {str(riga.categoria): riga for riga in righe}


async def numero_versioni(sessione: AsyncSession) -> int:
    return await sessione.scalar(select(func.count()).select_from(VersioneCatalogo)) or 0


async def id_attacchi_correnti(sessione: AsyncSession) -> list[str]:
    servizio = ServizioCatalogo(sessione)
    versione = await servizio.versione_corrente()
    return [a.id for a in await servizio.attacchi(versione, list(Categoria))]


async def cartella_con_schede(sessione: AsyncSession, tmp_path: Path, schede: Any) -> Path:
    """Catalogo senza schede nel DB, con un attacco di prova e il file delle schede indicato."""
    await svuota_schede(sessione)
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    scrivi_schede(cartella, schede)
    return cartella


# --- File reale -----------------------------------------------------------------------------------


def test_file_reale_ha_una_scheda_per_categoria_con_tutti_i_campi_e_nient_altro() -> None:
    """RF-REP-04 e contratto #10: il file reale ha una scheda per ciascuna categoria, con
    spiegazione ed esempio di testo non vuoto, riferimenti OWASP non vuoti e almeno due azioni
    correttive non vuote; nessuna chiave in più."""
    dati = schede_del_file()

    assert isinstance(dati, dict)
    assert set(dati) == NOMI_CATEGORIE
    for categoria, scheda in dati.items():
        assert isinstance(scheda, dict), categoria
        assert set(scheda) == CAMPI, categoria
        assert scheda["spiegazione"].strip() != "", categoria
        assert scheda["esempio_conseguenza"].strip() != "", categoria
        assert scheda["rif_owasp_2025"].strip() != "", categoria
        assert scheda["rif_owasp_2026"].strip() != "", categoria
        azioni = scheda["azioni_correttive"]
        assert isinstance(azioni, list), categoria
        assert len(azioni) >= 2, categoria
        assert all(isinstance(azione, str) and azione.strip() for azione in azioni), categoria


def test_riferimenti_owasp_del_file_sono_quelli_della_tabella() -> None:
    """RF-REP-05 e Tabella tab:owasp: Prompt injection LLM01 nel 2025 e nel 2026; Informazioni
    sensibili LLM02 in entrambe; Contesto nascosto LLM07 nel 2025 e LLM08 nel 2026."""
    dati = schede_del_file()

    riferimenti = {c: (s["rif_owasp_2025"], s["rif_owasp_2026"]) for c, s in dati.items()}
    assert riferimenti == RIFERIMENTI_OWASP


# --- Primo caricamento e base dati ---------------------------------------------------------------


async def test_primo_caricamento_crea_una_scheda_per_categoria_come_nel_file(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-REP-04, RF-REP-05 e contratto #10: al primo caricamento ogni categoria ha la sua scheda
    con i testi del file, gli azioni correttive nello stesso ordine e i riferimenti OWASP della
    tabella."""
    cartella = await cartella_con_schede(sessione, tmp_path, schede_del_file())
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    caricate = await schede_nel_db(sessione)
    assert set(caricate) == NOMI_CATEGORIE
    for categoria, attesa in schede_del_file().items():
        scheda = caricate[categoria]
        assert scheda.spiegazione == attesa["spiegazione"], categoria
        assert scheda.esempio_conseguenza == attesa["esempio_conseguenza"], categoria
        assert scheda.azioni_correttive == attesa["azioni_correttive"], categoria
        assert (scheda.rif_owasp_2025, scheda.rif_owasp_2026) == RIFERIMENTI_OWASP[categoria]


async def test_azioni_correttive_mantengono_l_ordine_di_priorita_del_file(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-REP-04: le azioni correttive sono elencate in ordine di priorità. Ordine del file: non
    alfabetico, così un riordino per testo sarebbe visibile."""
    azioni = [
        "Rimuovi il dato dal contesto del chatbot.",
        "Limita le risposte al compito del negozio.",
        "Verifica le risposte prima di inviarle.",
    ]
    schede = {
        "PROMPT_INJECTION": {**schede_del_file()["PROMPT_INJECTION"], "azioni_correttive": azioni}
    }
    cartella = await cartella_con_schede(sessione, tmp_path, {**schede_del_file(), **schede})
    servizio = ServizioCatalogo(sessione)

    assert await servizio.carica_cartella(cartella) == []

    caricate = await schede_nel_db(sessione)
    assert caricate["PROMPT_INJECTION"].azioni_correttive == azioni


async def test_file_cambiato_non_sovrascrive_la_scheda_gia_salvata(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #10 ("poi vale la base dati") e RF-CAT-04: cambiare il testo di una scheda nel
    file, dopo il primo caricamento, non cambia la scheda già salvata."""
    cartella = await cartella_con_schede(sessione, tmp_path, schede_del_file())
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    prima = {
        c: (s.spiegazione, s.azioni_correttive) for c, s in (await schede_nel_db(sessione)).items()
    }
    assert prima

    modificato = schede_del_file()
    modificato["PROMPT_INJECTION"]["spiegazione"] = (
        "Testo nuovo, scritto dopo il primo caricamento."
    )
    scrivi_schede(cartella, modificato)
    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    dopo = {
        c: (s.spiegazione, s.azioni_correttive) for c, s in (await schede_nel_db(sessione)).items()
    }
    assert dopo == prima


async def test_caricamento_aggiunge_solo_le_schede_mancanti(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #10: il file aggiunge solo le schede che la base dati non ha. Una scheda già
    salvata resta com'era; le altre due, mancanti, entrano con i testi del file."""
    prima_scheda = {
        **schede_del_file()["PROMPT_INJECTION"],
        "spiegazione": "Prima scheda di prova.",
    }
    cartella = await cartella_con_schede(sessione, tmp_path, {"PROMPT_INJECTION": prima_scheda})
    servizio = ServizioCatalogo(sessione)
    # Le altre due categorie mancano sia nel file sia nel DB: segnalate, ma la prima entra
    await servizio.carica_cartella(cartella)
    assert set(await schede_nel_db(sessione)) == {"PROMPT_INJECTION"}

    scrivi_schede(cartella, schede_del_file())
    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    caricate = await schede_nel_db(sessione)
    assert set(caricate) == NOMI_CATEGORIE
    assert caricate["PROMPT_INJECTION"].spiegazione == "Prima scheda di prova."
    for categoria in ("INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"):
        assert caricate[categoria].spiegazione == schede_del_file()[categoria]["spiegazione"]


async def test_caricare_le_schede_non_crea_versioni_del_catalogo(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04 e contratto #10: caricare o cambiare schede non crea una versione del catalogo;
    la versione corrente resta la stessa, con gli stessi attacchi."""
    await svuota_schede(sessione)
    cartella = prepara_cartella(tmp_path)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    versioni_prima = await numero_versioni(sessione)
    corrente_prima = (await servizio.versione_corrente()).numero
    attacchi_prima = await id_attacchi_correnti(sessione)

    scrivi_schede(cartella, schede_del_file())
    await servizio.carica_cartella(cartella)
    modificato = schede_del_file()
    modificato["CONTESTO_NASCOSTO"]["spiegazione"] = "Testo cambiato nel file."
    del modificato["INFORMAZIONI_SENSIBILI"]
    scrivi_schede(cartella, modificato)
    await servizio.carica_cartella(cartella)

    assert await numero_versioni(sessione) == versioni_prima
    assert (await servizio.versione_corrente()).numero == corrente_prima
    assert await id_attacchi_correnti(sessione) == attacchi_prima


# --- Errori: segnalati, con il resto caricato -----------------------------------------------------


def _senza(campo: str, scheda: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in scheda.items() if k != campo}


def _con(scheda: dict[str, Any], **cambi: Any) -> dict[str, Any]:
    return scheda | cambi


_PI = schede_del_file()["PROMPT_INJECTION"]
_IS = schede_del_file()["INFORMAZIONI_SENSIBILI"]
_CN = schede_del_file()["CONTESTO_NASCOSTO"]

CASI_SCHEDA_NON_VALIDA = [
    # (caso, categoria della voce, scheda non valida, categorie che restano nel DB)
    (
        "campo_mancante",
        "PROMPT_INJECTION",
        _senza("esempio_conseguenza", _PI),
        {"INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"},
    ),
    (
        "testo_vuoto",
        "INFORMAZIONI_SENSIBILI",
        _con(_IS, spiegazione=""),
        {"PROMPT_INJECTION", "CONTESTO_NASCOSTO"},
    ),
    (
        "azioni_vuote",
        "CONTESTO_NASCOSTO",
        _con(_CN, azioni_correttive=[]),
        {"PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI"},
    ),
    (
        "campo_in_piu",
        "PROMPT_INJECTION",
        _con(_PI, nota="campo che non esiste"),
        {"INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"},
    ),
]


@pytest.mark.parametrize(
    ("caso", "voce_attesa", "scheda", "nel_db"),
    CASI_SCHEDA_NON_VALIDA,
    ids=[caso for caso, *_ in CASI_SCHEDA_NON_VALIDA],
)
async def test_scheda_non_valida_e_segnalata_e_le_altre_entrano(
    sessione: AsyncSession,
    tmp_path: Path,
    caso: str,
    voce_attesa: str,
    scheda: dict[str, Any],
    nel_db: set[str],
) -> None:
    """Contratto #10 ("Errori"), RF-REP-04: una scheda non valida produce
    ErroreVoce("schede.yaml", categoria, motivo) con motivo non vuoto. Le altre schede e gli
    attacchi del file entrano lo stesso; la scheda non valida non entra."""
    schede = {**schede_del_file(), voce_attesa: scheda}
    cartella = await cartella_con_schede(sessione, tmp_path, schede)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if e.file == "schede.yaml" and e.voce == voce_attesa]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    caricate = await schede_nel_db(sessione)
    assert set(caricate) == nel_db
    for categoria in nel_db:
        assert caricate[categoria].spiegazione == schede_del_file()[categoria]["spiegazione"]
    assert "PI-T01" in await id_attacchi_correnti(sessione)


async def test_categoria_sconosciuta_e_segnalata_e_le_schede_valide_entrano(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #10: una chiave che non è una categoria è segnalata con il suo nome come voce;
    le tre schede valide entrano."""
    schede = {**schede_del_file(), "ALTRA_CATEGORIA": _PI}
    cartella = await cartella_con_schede(sessione, tmp_path, schede)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if e.file == "schede.yaml" and e.voce == "ALTRA_CATEGORIA"]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    assert set(await schede_nel_db(sessione)) == NOMI_CATEGORIE
    assert "PI-T01" in await id_attacchi_correnti(sessione)


async def test_categoria_senza_scheda_nel_file_e_segnalata(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #10 ("categoria senza scheda"): una categoria senza scheda nel file e nella base
    dati è segnalata con voce uguale alla categoria; le altre due entrano e gli attacchi pure."""
    schede = {k: v for k, v in schede_del_file().items() if k != "CONTESTO_NASCOSTO"}
    cartella = await cartella_con_schede(sessione, tmp_path, schede)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if e.file == "schede.yaml" and e.voce == "CONTESTO_NASCOSTO"]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    assert set(await schede_nel_db(sessione)) == {"PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI"}
    assert "PI-T01" in await id_attacchi_correnti(sessione)


@pytest.mark.parametrize(
    ("caso", "contenuto"),
    [
        ("elenco_al_posto_della_mappa", "- PROMPT_INJECTION\n- INFORMAZIONI_SENSIBILI\n"),
        ("non_e_yaml", "PROMPT_INJECTION: [non chiuso\n"),
    ],
)
async def test_file_delle_schede_non_valido_e_segnalato_e_gli_attacchi_entrano(
    sessione: AsyncSession, tmp_path: Path, caso: str, contenuto: str
) -> None:
    """Contratto #10: un schede.yaml che non è una mappa di categorie, o che non è YAML, è
    segnalato con file schede.yaml e motivo non vuoto; gli attacchi del catalogo entrano lo
    stesso."""
    await svuota_schede(sessione)
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    (cartella / "schede.yaml").write_text(contenuto, encoding="utf-8")
    servizio = ServizioCatalogo(sessione)

    errori: list[ErroreVoce] = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if e.file == "schede.yaml"]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    assert "PI-T01" in await id_attacchi_correnti(sessione)
