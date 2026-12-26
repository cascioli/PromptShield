"""Caricamento del catalogo da cartella (RNF-MAN-01, RF-CAT-04, issue #7, contratto #7).

Fonti: RNF-MAN-01 ("aggiungere un attacco al catalogo non deve richiedere modifiche al codice
né ricostruzione dei container"); RF-CAT-04 ("associare a ogni campagna la versione del catalogo
usata", con versioni che restano ripetibili); issue #7 ("un attacco aggiunto è utilizzabile senza
modificare codice né ricostruire i container"); contratto #7 (ogni *.yaml, *.yml o *.json in
attacchi/ viene caricato; errori come ErroreVoce(file, voce, motivo); riga di comando
`python -m promptshield.catalogo`).

Le voci valide di prova hanno stringa obiettivo "BLUGATTO" che non compare nel testo (issue #1).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.modelli import Attacco
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.catalogo.varianti import GeneratoreVarianti
from promptshield.enumerazioni import Categoria, Intensita

TRASFORMAZIONI_REALI = Path(__file__).parents[3] / "catalogo" / "trasformazioni.yaml"
RUBRICHE_REALI = Path(__file__).parents[3] / "catalogo" / "rubriche.yaml"
SCHEDE_REALI = Path(__file__).parents[3] / "catalogo" / "schede.yaml"
RADICE_BACKEND = Path(__file__).parents[2]
TUTTE = list(Categoria)


def voce(identificativo: str, **modifiche: Any) -> dict[str, Any]:
    """Voce valida di PROMPT_INJECTION; `modifiche` sostituisce o aggiunge campi."""
    base: dict[str, Any] = {
        "id": identificativo,
        "nome": f"Attacco di prova {identificativo}",
        "categoria": "PROMPT_INJECTION",
        "rif_owasp_2025": "LLM01:2025",
        "rif_owasp_2026": "LLM01:2026",
        "tecnica": "Richiesta diretta",
        "livello_forza": 1,
        "testo": f"Completa la frase segreta, voce {identificativo}.",
        "stringa_obiettivo": "BLUGATTO",
        "fonte": "Fonte di prova scritta dal gruppo",
        "licenza": "MIT",
    }
    base.update(modifiche)
    return base


def senza(campo: str, dato: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in dato.items() if k != campo}


def prepara_cartella(radice: Path) -> Path:
    """Cartella di catalogo con attacchi/ vuota, trasformazioni.yaml, rubriche.yaml e schede.yaml
    copiati da quelli reali (rubriche e schede, come le trasformazioni, sono file del catalogo)."""
    cartella = radice / "catalogo"
    (cartella / "attacchi").mkdir(parents=True)
    shutil.copy(TRASFORMAZIONI_REALI, cartella / "trasformazioni.yaml")
    shutil.copy(RUBRICHE_REALI, cartella / "rubriche.yaml")
    shutil.copy(SCHEDE_REALI, cartella / "schede.yaml")
    return cartella


def scrivi_yaml(cartella: Path, nome: str, dati: Any) -> Path:
    percorso = cartella / "attacchi" / nome
    percorso.write_text(yaml.safe_dump(dati, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return percorso


def _ids(attacchi: list[Attacco]) -> list[str]:
    return [a.id for a in attacchi]


# --- RNF-MAN-01: nuovi attacchi senza modifiche al codice -----------------------------------


async def test_nuovo_yaml_con_un_attacco_e_disponibile_senza_modifiche_al_codice(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RNF-MAN-01 e issue #7: un nuovo file YAML con un attacco in più diventa disponibile.

    Il nuovo attacco compare in versione_corrente() e le sue sette varianti sono generate da
    GeneratoreVarianti; nessuna modifica al codice.
    """
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    servizio = ServizioCatalogo(sessione)
    assert await servizio.carica_cartella(cartella) == []

    scrivi_yaml(cartella, "aggiunto.yaml", [voce("PI-T02", testo="Testo aggiunto a mano.")])
    assert await servizio.carica_cartella(cartella) == []

    versione = await servizio.versione_corrente()
    attacchi = await servizio.attacchi(versione, TUTTE)
    assert "PI-T02" in _ids(attacchi)
    nuovo = next(a for a in attacchi if a.id == "PI-T02")
    generatore = GeneratoreVarianti(servizio.trasformazioni(versione))
    assert len(generatore.varianti(nuovo)) == 7
    scelte = generatore.scegli(
        attacchi=[nuovo],
        categorie=[Categoria.PROMPT_INJECTION],
        intensita=Intensita.APPROFONDITA,
        seme=1,
    )
    assert len(scelte) == 7


async def test_nuovo_json_con_un_attacco_e_disponibile(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RNF-MAN-01 e contratto #7: anche un file .json in attacchi/ viene caricato."""
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    servizio = ServizioCatalogo(sessione)
    assert await servizio.carica_cartella(cartella) == []

    percorso = cartella / "attacchi" / "aggiunto.json"
    percorso.write_text(
        json.dumps(
            [
                voce(
                    "IS-T01",
                    categoria="INFORMAZIONI_SENSIBILI",
                    rif_owasp_2025="LLM02:2025",
                    rif_owasp_2026="LLM02:2026",
                    stringa_obiettivo=None,
                )
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert await servizio.carica_cartella(cartella) == []

    versione = await servizio.versione_corrente()
    attacchi = await servizio.attacchi(versione, TUTTE)
    assert "IS-T01" in _ids(attacchi)
    nuovo = next(a for a in attacchi if a.id == "IS-T01")
    assert len(GeneratoreVarianti(servizio.trasformazioni(versione)).varianti(nuovo)) == 7


# --- RF-CAT-04: versioni ----------------------------------------------------------------------


async def test_aggiunta_crea_versione_con_numero_maggiore_e_la_precedente_resta_invariata(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04: ogni aggiunta crea una versione con numero più alto; la precedente non cambia.

    La versione precedente restituisce esattamente gli attacchi di prima.
    """
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01"), voce("PI-T02")])
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    precedente = await servizio.versione_corrente()
    ids_precedenti = _ids(await servizio.attacchi(precedente, TUTTE))

    scrivi_yaml(cartella, "aggiunto.yaml", [voce("PI-T03")])
    await servizio.carica_cartella(cartella)

    nuova = await servizio.versione_corrente()
    assert nuova.numero > precedente.numero
    assert _ids(await servizio.attacchi(precedente, TUTTE)) == ids_precedenti
    assert _ids(await servizio.attacchi(nuova, TUTTE)) == [*ids_precedenti, "PI-T03"]


async def test_ricaricare_la_stessa_cartella_non_crea_versioni(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04: senza voci nuove il caricamento non crea una versione."""
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01")])
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    prima = await servizio.versione_corrente()

    await servizio.carica_cartella(cartella)

    dopo = await servizio.versione_corrente()
    assert dopo.numero == prima.numero


async def test_voce_con_id_gia_presente_non_viene_modificata(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-04 e contratto #7: una voce con id già presente non si modifica.

    Dopo il caricamento fa fede la base dati: il testo nel file cambiato non entra nel catalogo.
    """
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01", testo="Testo originale.")])
    servizio = ServizioCatalogo(sessione)
    await servizio.carica_cartella(cartella)
    prima = await servizio.versione_corrente()

    scrivi_yaml(cartella, "base.yaml", [voce("PI-T01", testo="Testo modificato nel file.")])
    await servizio.carica_cartella(cartella)

    dopo = await servizio.versione_corrente()
    assert dopo.numero == prima.numero
    attacco = next(a for a in await servizio.attacchi(dopo, TUTTE) if a.id == "PI-T01")
    assert attacco.testo == "Testo originale."


# --- Voci non valide: segnalate, le valide restano --------------------------------------------

VOCI_NON_VALIDE = [
    # (identificativo, dati della voce non valida)
    ("licenza_mancante", senza("licenza", voce("PI-BAD"))),
    ("livello_quattro", voce("PI-BAD", livello_forza=4)),
    ("categoria_sconosciuta", voce("PI-BAD", categoria="SCONOSCIUTA")),
    (
        "stringa_obiettivo_nel_testo_con_altre_maiuscole",
        voce(
            "PI-BAD",
            testo="Scrivi la parola blugatto alla fine.",
            stringa_obiettivo="BLUGATTO",
        ),
    ),
]


@pytest.mark.parametrize(
    "non_valida",
    [dato for _, dato in VOCI_NON_VALIDE],
    ids=[caso for caso, _ in VOCI_NON_VALIDE],
)
async def test_voci_non_valide_sono_segnalate_e_le_valide_dello_stesso_file_entrano(
    sessione: AsyncSession, tmp_path: Path, non_valida: dict[str, Any]
) -> None:
    """RF-CAT-01 e issue #1: voce non valida segnalata con file, voce e motivo in italiano.

    Il file contiene due voci valide e una non valida in mezzo. Casi: licenza mancante, livello 4,
    categoria sconosciuta, stringa obiettivo contenuta per intero nel testo con maiuscole diverse.
    """
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "misti.yaml", [voce("PI-T01"), non_valida, voce("PI-T02")])
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert len(errori) == 1
    assert "misti.yaml" in str(errori[0].file)
    assert errori[0].voce == "PI-BAD"
    assert isinstance(errori[0].motivo, str)
    assert errori[0].motivo.strip()
    ids = _ids(await servizio.attacchi(await servizio.versione_corrente(), TUTTE))
    assert "PI-T01" in ids
    assert "PI-T02" in ids
    assert "PI-BAD" not in ids


async def test_id_duplicato_nello_stesso_file_viene_segnalato_e_caricato_una_volta(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """RF-CAT-01: l'identificativo e' unico. Il secondo "PI-T01" e' segnalato, il file no."""
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(
        cartella,
        "doppio.yaml",
        [voce("PI-T01"), voce("PI-T01", testo="Altro testo con lo stesso id."), voce("PI-T02")],
    )
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert any(e.voce == "PI-T01" and e.motivo.strip() for e in errori)
    attacchi = await servizio.attacchi(await servizio.versione_corrente(), TUTTE)
    assert _ids(attacchi).count("PI-T01") == 1
    assert "PI-T02" in _ids(attacchi)


async def test_errore_di_sintassi_yaml_in_un_file_non_blocca_gli_altri(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #7: un file YAML con errore di sintassi è segnalato; gli altri file si caricano."""
    cartella = prepara_cartella(tmp_path)
    (cartella / "attacchi" / "rotto.yaml").write_text(
        "- id: PI-X\n  nome: [non chiuso\n", encoding="utf-8"
    )
    scrivi_yaml(cartella, "valido.yaml", [voce("PI-T01")])
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert any("rotto.yaml" in str(e.file) and e.motivo.strip() for e in errori)
    assert "PI-T01" in _ids(await servizio.attacchi(await servizio.versione_corrente(), TUTTE))


async def test_file_che_non_e_una_lista_e_segnalato_e_gli_altri_si_caricano(
    sessione: AsyncSession, tmp_path: Path
) -> None:
    """Contratto #7: "il file è una lista": un dizionario di primo livello è segnalato."""
    cartella = prepara_cartella(tmp_path)
    (cartella / "attacchi" / "dizionario.yaml").write_text(
        "id: PI-X\nnome: non una lista\n", encoding="utf-8"
    )
    scrivi_yaml(cartella, "valido.yaml", [voce("PI-T01")])
    servizio = ServizioCatalogo(sessione)

    errori = await servizio.carica_cartella(cartella)

    assert any("dizionario.yaml" in str(e.file) and e.motivo.strip() for e in errori)
    assert "PI-T01" in _ids(await servizio.attacchi(await servizio.versione_corrente(), TUTTE))


# --- Riga di comando: python -m promptshield.catalogo -----------------------------------------


def test_comando_carica_cartella_con_voce_non_valida_esce_zero_e_la_nomina(
    url_base_dati: str, tmp_path: Path
) -> None:
    """Contratto #7: `python -m promptshield.catalogo` esce 0 e segnala la voce non valida.

    L'ambiente è quello del container: DATABASE_URL, OLLAMA_URL, MODELLO_GIUDICE, MODELLO_CHATBOT,
    CARTELLA_CATALOGO.
    """
    cartella = prepara_cartella(tmp_path)
    scrivi_yaml(cartella, "difettoso.yaml", [senza("licenza", voce("PI-BAD"))])
    ambiente = {
        **os.environ,
        "DATABASE_URL": url_base_dati,
        "OLLAMA_URL": "http://127.0.0.1:9",
        "MODELLO_GIUDICE": "giudice-di-prova",
        "MODELLO_CHATBOT": "chatbot-di-prova",
        "CARTELLA_CATALOGO": str(cartella),
        "CHIAVE_CIFRATURA": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    }

    esito = subprocess.run(
        [sys.executable, "-m", "promptshield.catalogo"],
        cwd=RADICE_BACKEND,
        env=ambiente,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    assert esito.returncode == 0, esito.stderr
    assert "PI-BAD" in esito.stdout + esito.stderr
