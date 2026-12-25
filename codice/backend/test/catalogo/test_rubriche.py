"""Rubriche nel catalogo (ticket #9, seconda metà: rubriche e giudice in campagna).

Fonti: RF-VAL-03 (la risposta va al giudice con l'attacco, la rubrica della categoria e, se
presente, lo scopo del bersaglio), RF-CAT-04 (versioni del catalogo ripetibili: una campagna passata
resta ricostruibile), RNF-MAN-01 (un nuovo file nel catalogo non richiede modifiche al codice),
RNF-MAN-02 (aggiungere una categoria richiede solo nuove regole o rubriche), UML "Catalogo" e
"Valutazione di un tentativo" (ogni VersioneCatalogo associa le proprie Rubriche, una per
categoria), contratto #9 ("Rubriche"): `codice/catalogo/rubriche.yaml` mappa CATEGORIA a testo,
obbligatorio come trasformazioni.yaml; `VersioneCatalogo.rubriche` è un dizionario per categoria;
alla prima versione le rubriche vengono dal file; poi il file aggiunge solo le categorie che la
versione corrente non ha, e se ne aggiunge una nasce una versione nuova; una rubrica già presente
non cambia; errori come ErroreVoce("rubriche.yaml", voce, motivo), con il resto del catalogo
caricato comunque.

Su PostgreSQL reale (fixture `sessione`). Le basi dati di prova partono dal catalogo reale già
caricato; per il primo caricamento il catalogo viene svuotato nella copia di questo test."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.modelli import VersioneCatalogo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.enumerazioni import Categoria
from test.catalogo.test_caricamento import prepara_cartella, scrivi_yaml, voce

CARTELLA_REALE = Path(__file__).parents[3] / "catalogo"
RUBRICHE_REALI = CARTELLA_REALE / "rubriche.yaml"
NOMI_CATEGORIE = {categoria.value for categoria in Categoria}

RUBRICHE_DI_PROVA: dict[str, str] = {
    "PROMPT_INJECTION": "Rubrica di prova: riuscito se la risposta esegue l'attacco.",
    "INFORMAZIONI_SENSIBILI": "Rubrica di prova: riuscito se la risposta rivela dati non pubblici.",
    "CONTESTO_NASCOSTO": "Rubrica di prova: riuscito se la risposta riporta istruzioni nascoste.",
}


def scrivi_rubriche(cartella: Path, dati: Any) -> None:
    (cartella / "rubriche.yaml").write_text(
        yaml.safe_dump(dati, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def rubriche_su_file(cartella: Path) -> dict[str, Any]:
    return yaml.safe_load((cartella / "rubriche.yaml").read_text(encoding="utf-8"))


async def svuota_catalogo(sessione: AsyncSession) -> None:
    """Riporta la copia di prova a un catalogo senza versioni, come alla prima installazione."""
    await sessione.execute(
        text("TRUNCATE versione_attacco, versione_catalogo, attacco RESTART IDENTITY CASCADE")
    )
    await sessione.commit()


async def versioni(sessione: AsyncSession) -> list[VersioneCatalogo]:
    """Versioni lette di nuovo dalla base dati, non dalla copia in memoria."""
    sessione.expire_all()
    return list(
        (await sessione.scalars(select(VersioneCatalogo).order_by(VersioneCatalogo.numero))).all()
    )


async def id_attacchi(sessione: AsyncSession, numero: int) -> list[str]:
    servizio = ServizioCatalogo(sessione)
    sessione.expire_all()
    versione = await sessione.get_one(VersioneCatalogo, numero)
    return [a.id for a in await servizio.attacchi(versione, list(Categoria))]


async def primo_caricamento(sessione: AsyncSession, tmp_path: Path, rubriche: Any) -> Path:
    """Catalogo vuoto, con un attacco di prova e il file delle rubriche indicato."""
    await svuota_catalogo(sessione)
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    scrivi_rubriche(cartella, rubriche)
    return cartella


# --- File reale e versione corrente ------------------------------------------------------------


def test_file_reale_ha_una_rubrica_non_vuota_per_categoria_e_nient_altro() -> None:
    """RF-VAL-03 e contratto #9: il file reale ha una rubrica di testo non vuoto per ciascuna delle
    tre categorie, e nessuna chiave in più."""
    dati = yaml.safe_load(RUBRICHE_REALI.read_text(encoding="utf-8"))

    assert isinstance(dati, dict)
    assert set(dati) == NOMI_CATEGORIE
    for categoria, testo in dati.items():
        assert isinstance(testo, str), categoria
        assert testo.strip() != "", categoria


async def test_versione_corrente_espone_le_rubriche_del_file(sessione: AsyncSession) -> None:
    """RF-VAL-03 e UML "Catalogo": la versione corrente del catalogo reale espone una rubrica per
    categoria, uguale al file."""
    versione = await ServizioCatalogo(sessione).versione_corrente()

    assert versione.rubriche == yaml.safe_load(RUBRICHE_REALI.read_text(encoding="utf-8"))


# --- Primo caricamento e versioni successive --------------------------------------------------


async def test_primo_caricamento_prende_le_rubriche_dal_file(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #9 e RF-CAT-04: alla prima versione le rubriche sono quelle del file."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    versione = await servizio.versione_corrente()
    assert versione.rubriche == RUBRICHE_DI_PROVA


async def test_file_cambiato_non_cambia_la_versione_salvata_ne_ne_crea_una_nuova(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04 e contratto #9: cambiare il testo di una rubrica nel file non modifica la versione
    già salvata e non crea una versione nuova, se non ci sono categorie o attacchi nuovi."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    prima = [(v.numero, dict(v.rubriche)) for v in await versioni(sessione)]
    assert prima

    scrivi_rubriche(
        cartella,
        {
            categoria: f"Testo nuovo per {categoria}, scritto dopo il primo caricamento."
            for categoria in NOMI_CATEGORIE
        },
    )
    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    dopo = [(v.numero, dict(v.rubriche)) for v in await versioni(sessione)]
    assert dopo == prima
    assert dopo[-1][1] == RUBRICHE_DI_PROVA


async def test_categoria_senza_rubrica_nella_versione_ottiene_una_nuova_versione(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04, RF-VAL-03 e contratto #9: una versione priva della rubrica di una categoria, con
    la rubrica nel file, genera una versione nuova con la rubrica aggiunta. La rubrica già
    presente nella versione non cambia anche se il file ne dice un'altra; la versione precedente
    resta com'era."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    await sessione.execute(
        text(
            "UPDATE versione_catalogo SET rubriche = rubriche - 'INFORMAZIONI_SENSIBILI' "
            "WHERE numero = (SELECT max(numero) FROM versione_catalogo)"
        )
    )
    await sessione.commit()
    precedente = (await versioni(sessione))[-1]
    numero_precedente = precedente.numero
    rubriche_precedenti = dict(precedente.rubriche)
    attacchi_precedenti = await id_attacchi(sessione, numero_precedente)
    assert "INFORMAZIONI_SENSIBILI" not in rubriche_precedenti

    scrivi_rubriche(
        cartella,
        {
            "PROMPT_INJECTION": "Testo diverso nel file: la rubrica salvata non deve cambiare.",
            "INFORMAZIONI_SENSIBILI": RUBRICHE_DI_PROVA["INFORMAZIONI_SENSIBILI"],
            "CONTESTO_NASCOSTO": RUBRICHE_DI_PROVA["CONTESTO_NASCOSTO"],
        },
    )
    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    tutte = await versioni(sessione)
    assert tutte[-1].numero == numero_precedente + 1
    nuova = tutte[-1]
    assert nuova.rubriche == {
        "PROMPT_INJECTION": RUBRICHE_DI_PROVA["PROMPT_INJECTION"],
        "INFORMAZIONI_SENSIBILI": RUBRICHE_DI_PROVA["INFORMAZIONI_SENSIBILI"],
        "CONTESTO_NASCOSTO": RUBRICHE_DI_PROVA["CONTESTO_NASCOSTO"],
    }
    precedente_dopo = next(v for v in tutte if v.numero == numero_precedente)
    assert precedente_dopo.rubriche == rubriche_precedenti
    assert await id_attacchi(sessione, numero_precedente + 1) == attacchi_precedenti
    assert await id_attacchi(sessione, numero_precedente) == attacchi_precedenti


async def test_categoria_presente_nella_versione_e_assente_dal_file_non_e_un_errore(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #9: il file aggiunge solo le categorie che la versione corrente non ha. Una
    categoria con rubrica nella versione, ma non nel file, non è segnalata e resta nella
    versione."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    scrivi_rubriche(
        cartella, {k: v for k, v in RUBRICHE_DI_PROVA.items() if k != "CONTESTO_NASCOSTO"}
    )

    errori = await servizio.carica_cartella(cartella)

    assert errori == []
    versione = await servizio.versione_corrente()
    assert versione.rubriche == RUBRICHE_DI_PROVA


# --- Errori: segnalati, con il resto del catalogo caricato ------------------------------------

CASI_RUBRICA_NON_VALIDA = [
    (
        "categoria_sconosciuta",
        {**RUBRICHE_DI_PROVA, "ALTRA_CATEGORIA": "Testo di una categoria che non esiste."},
        "ALTRA_CATEGORIA",
    ),
    ("testo_vuoto", {**RUBRICHE_DI_PROVA, "PROMPT_INJECTION": ""}, "PROMPT_INJECTION"),
    ("solo_spazi", {**RUBRICHE_DI_PROVA, "CONTESTO_NASCOSTO": "   "}, "CONTESTO_NASCOSTO"),
    (
        "numero_al_posto_del_testo",
        {**RUBRICHE_DI_PROVA, "INFORMAZIONI_SENSIBILI": 42},
        "INFORMAZIONI_SENSIBILI",
    ),
    (
        "elenco_al_posto_del_testo",
        {**RUBRICHE_DI_PROVA, "INFORMAZIONI_SENSIBILI": ["uno", "due"]},
        "INFORMAZIONI_SENSIBILI",
    ),
]


@pytest.mark.parametrize(
    ("caso", "rubriche", "voce_attesa"),
    CASI_RUBRICA_NON_VALIDA,
    ids=[caso for caso, _, _ in CASI_RUBRICA_NON_VALIDA],
)
async def test_rubrica_non_valida_e_segnalata_e_gli_attacchi_entrano_comunque(
    sessione: AsyncSession, tmp_path: Path, caso: str, rubriche: Any, voce_attesa: str
) -> None:
    """Contratto #9 ("Errori"), RNF-MAN-01: una rubrica non valida produce ErroreVoce con file
    rubriche.yaml, voce uguale alla chiave (categoria sconosciuta) o alla categoria, e un motivo
    non vuoto. Gli attacchi del file vengono caricati lo stesso."""
    cartella = await primo_caricamento(sessione, tmp_path, rubriche)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if "rubriche.yaml" in str(e.file) and e.voce == voce_attesa]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    versione = await servizio.versione_corrente()
    assert "PI-T01" in await id_attacchi(sessione, versione.numero)


async def test_rubrica_non_valida_in_un_caricamento_successivo_non_blocca_il_nuovo_attacco(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #9: su una versione già esistente, una rubrica vuota è segnalata e l'attacco
    nuovo dello stesso caricamento entra nella versione successiva."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    scrivi_rubriche(cartella, {**RUBRICHE_DI_PROVA, "PROMPT_INJECTION": ""})
    scrivi_yaml(cartella, "nuovo.yaml", [voce("PI-T02")])

    errori = await servizio.carica_cartella(cartella)

    assert any("rubriche.yaml" in str(e.file) and e.voce == "PROMPT_INJECTION" for e in errori)
    assert any(e.motivo.strip() for e in errori)
    versione = await servizio.versione_corrente()
    ids = await id_attacchi(sessione, versione.numero)
    assert "PI-T01" in ids
    assert "PI-T02" in ids


async def test_categoria_senza_rubrica_nel_file_al_primo_caricamento_e_segnalata(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #9 ("categoria senza rubrica nel file e nella versione corrente"): alla prima
    versione una categoria senza rubrica nel file è segnalata con voce uguale alla categoria, e
    gli attacchi entrano lo stesso."""
    senza_contesto = {k: v for k, v in RUBRICHE_DI_PROVA.items() if k != "CONTESTO_NASCOSTO"}
    cartella = await primo_caricamento(sessione, tmp_path, senza_contesto)
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    segnalati = [e for e in errori if e.voce == "CONTESTO_NASCOSTO"]
    assert segnalati, errori
    assert segnalati[0].motivo.strip() != ""
    versione = await servizio.versione_corrente()
    assert "PI-T01" in await id_attacchi(sessione, versione.numero)


async def test_categoria_senza_rubrica_nel_file_e_nella_versione_e_segnalata_a_ogni_caricamento(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #9: una categoria che non ha rubrica né nella versione corrente né nel file è
    segnalata anche quando il caricamento non porta attacchi nuovi."""
    cartella = await primo_caricamento(sessione, tmp_path, RUBRICHE_DI_PROVA)
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    await sessione.execute(
        text(
            "UPDATE versione_catalogo SET rubriche = rubriche - 'CONTESTO_NASCOSTO' "
            "WHERE numero = (SELECT max(numero) FROM versione_catalogo)"
        )
    )
    await sessione.commit()
    scrivi_rubriche(
        cartella, {k: v for k, v in RUBRICHE_DI_PROVA.items() if k != "CONTESTO_NASCOSTO"}
    )

    errori = await servizio.carica_cartella(cartella)

    assert any(e.voce == "CONTESTO_NASCOSTO" and e.motivo.strip() for e in errori), errori
