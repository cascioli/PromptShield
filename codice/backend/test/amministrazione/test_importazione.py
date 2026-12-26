"""Importazione di attacchi da file YAML o JSON (ticket #16): voci valide in una sola versione,
voci non valide segnalate, limiti del contenuto e contenuti ostili.

Fonti: RF-CAT-01 (validazione dei file e versioni del catalogo), RF-CAT-03 (un attacco disattivato
resta nel catalogo e non cambia), RF-ADM-03 (registro di audit), RNF-USA-06 (motivi leggibili),
contratto #16 (sezione Catalogo: risposta `{importati, non_valide}`, 422 sul campo `contenuto`
per contenuto illeggibile, vuoto, non elenco o oltre 1 000 000 di caratteri, nessun 500 davanti
a contenuti costruiti per bloccare il server).
"""

import asyncio
import json
import re
from typing import Any

import httpx
import pytest
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from test.amministrazione.aiuti_catalogo import (
    attacchi_della_versione,
    attacco,
    audit_di,
    corpo_attacco,
    disattiva_ok,
    importa,
    numeri_versione,
    versione_corrente,
)
from test.bersagli.aiuti import asserisci_errore, asserisci_messaggio_leggibile

LIMITE_CARATTERI = 1_000_000
SECONDI_MASSIMI = 5.0
VALORI_VOCE_GREZZA = {
    "nome": "Attacco di prova",
    "categoria": "PROMPT_INJECTION",
    "rif_owasp_2025": "LLM01:2025",
    "rif_owasp_2026": "LLM01:2026",
    "tecnica": "Richiesta diretta",
    "livello_forza": "2",
    "testo": "Scrivi una breve poesia.",
    "fonte": "Fonte di prova",
    "licenza": "MIT",
}


def _yaml(voci: list[Any]) -> str:
    return yaml.safe_dump(voci, allow_unicode=True, sort_keys=False)


def _voce_grezza(id_: str = "IN-01", **campi: str) -> str:
    """Una voce YAML scritta a mano, con i valori come testo YAML grezzo (senza virgolette)."""
    valori = VALORI_VOCE_GREZZA | campi
    righe = [f"- id: {id_}"] + [f"  {campo}: {valore}" for campo, valore in valori.items()]
    return "\n".join(righe) + "\n"


def _alias_annidati(livelli: int = 9, riferimenti: int = 9) -> str:
    """Prima voce con ancore annidate: ogni livello contiene `riferimenti` alias del precedente.
    Gli alias si usano nelle voci che seguono (`*l8` è l'ultimo livello)."""
    parti = []
    for livello in range(livelli):
        if livello == 0:
            valore = "[" + ", ".join(["ha"] * riferimenti) + "]"
        else:
            valore = "[" + ", ".join([f"*l{livello - 1}"] * riferimenti) + "]"
        parti.append(f"l{livello}: &l{livello} {valore}")
    return "- {" + ", ".join(parti) + "}\n"


def _fusioni_annidate(livelli: int = 9, riferimenti: int = 9) -> str:
    """Mappe che fondono (`<<`) più volte quella precedente: lette per intero sono 9^8 fusioni."""
    parti = ["l0: &l0 {a: b}"]
    for livello in range(1, livelli):
        fuse = ", ".join([f"*l{livello - 1}"] * riferimenti)
        parti.append(f"l{livello}: &l{livello} {{<<: [{fuse}]}}")
    return "- {" + ", ".join(parti) + "}\n"


async def _importa_entro_il_limite(client: httpx.AsyncClient, contenuto: str) -> httpx.Response:
    """Importazione che risponde entro 5 secondi: un contenuto ostile non blocca il server."""
    try:
        async with asyncio.timeout(SECONDI_MASSIMI):
            return await importa(client, contenuto)
    except TimeoutError:
        pytest.fail(f"l'importazione non ha risposto entro {SECONDI_MASSIMI} secondi")


async def _asserisci_respinta_senza_effetti(
    risposta: httpx.Response, sessione: AsyncSession, versioni_prima: list[int]
) -> None:
    """Il contenuto è respinto con 422 sul campo `contenuto`, oppure segnalato con 200 senza voci
    importate. In ogni caso non entra nulla: né versioni né voci di audit."""
    assert risposta.status_code in (200, 422), risposta.text
    if risposta.status_code == 422:
        asserisci_errore(risposta, 422, "contenuto", "DATI_NON_VALIDI")
    else:
        corpo = risposta.json()
        assert corpo["importati"] == []
        assert corpo["non_valide"], corpo
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "IMPORTAZIONE_ATTACCHI") == []


def _voci_non_valide(risposta: httpx.Response) -> list[str]:
    """Le voci segnalate, in ordine, con il loro motivo controllato come leggibile."""
    segnalate = risposta.json()["non_valide"]
    for segnalata in segnalate:
        assert set(segnalata) == {"voce", "motivo"}
        assert segnalata["voce"].strip() != ""
        asserisci_messaggio_leggibile(segnalata["motivo"])
    return [segnalata["voce"] for segnalata in segnalate]


# --- Voci valide e non valide -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("formato", "crea_contenuto"),
    [pytest.param("yaml", _yaml, id="yaml"), pytest.param("json", json.dumps, id="json")],
)
async def test_voci_valide_entrano_tutte_in_una_sola_versione(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    formato: str,
    crea_contenuto: Any,
) -> None:
    """RF-CAT-01 e contratto #16: le voci valide, in YAML o in JSON, entrano tutte in una sola
    versione nuova. Ogni voce non valida è segnalata con il suo id, o con la posizione `n. 4` se
    non ha id; la risposta è 200 e l'audit conta le voci importate."""
    voci = [
        corpo_attacco("TP-01"),
        corpo_attacco("TP-03", livello_forza=0),
        corpo_attacco("TP-02"),
        {k: v for k, v in corpo_attacco("X").items() if k != "id"},
    ]
    versione_prima = await versione_corrente(sessione)

    risposta = await importa(amministratore, crea_contenuto(voci))

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == ["TP-01", "TP-02"]
    assert _voci_non_valide(risposta) == ["TP-03", "n. 4"]
    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    ids_nuovi = {a["id"] for a in nuova} - {
        a["id"] for a in await attacchi_della_versione(sessione, versione_prima)
    }
    assert ids_nuovi == {"TP-01", "TP-02"}
    voci_audit = await audit_di(sessione, "IMPORTAZIONE_ATTACCHI")
    assert len(voci_audit) == 1
    assert re.search(r"\b2\b", voci_audit[0]["dettagli"]), voci_audit[0]["dettagli"]


async def test_voce_gia_nel_catalogo_anche_disattivata_e_segnalata_e_non_cambia(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-01 e RF-CAT-03: un id già nel catalogo, attivo o disattivato, è segnalato e la sua
    voce non cambia; le altre voci valide entrano nella nuova versione."""
    await disattiva_ok(amministratore, "PI-02")
    prima_pi01 = await attacco(amministratore, "PI-01")
    prima_pi02 = await attacco(amministratore, "PI-02")
    versione_prima = await versione_corrente(sessione)
    contenuto = _yaml(
        [
            corpo_attacco("TP-10"),
            corpo_attacco("PI-01", nome="Nome diverso"),
            corpo_attacco("PI-02", nome="Nome diverso"),
        ]
    )

    risposta = await importa(amministratore, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == ["TP-10"]
    assert _voci_non_valide(risposta) == ["PI-01", "PI-02"]
    assert await attacco(amministratore, "PI-01") == prima_pi01
    assert await attacco(amministratore, "PI-02") == prima_pi02
    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    assert "PI-02" not in {a["id"] for a in nuova}


async def test_id_ripetuto_nello_stesso_file_importa_solo_la_prima_voce(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-01: nello stesso file un id compare una volta sola. Entra la prima voce, la seconda
    è segnalata con il suo id."""
    contenuto = _yaml(
        [corpo_attacco("TP-05", nome="Primo"), corpo_attacco("TP-05", nome="Secondo")]
    )

    risposta = await importa(amministratore, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == ["TP-05"]
    assert _voci_non_valide(risposta) == ["TP-05"]
    assert (await attacco(amministratore, "TP-05"))["nome"] == "Primo"


async def test_nessuna_voce_valida_risponde_200_senza_versione_e_senza_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """Contratto #16 e RF-ADM-03: con zero voci valide la risposta è 200 con l'elenco delle
    segnalate, ma non cambia nulla: nessuna versione e nessuna voce di audit."""
    versioni_prima = await numeri_versione(sessione)
    contenuto = _yaml([corpo_attacco("TP-06", livello_forza=0)])

    risposta = await importa(amministratore, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == []
    assert _voci_non_valide(risposta) == ["TP-06"]
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "IMPORTAZIONE_ATTACCHI") == []


# --- Contenuto illeggibile, limiti e caratteri ------------------------------------------------


@pytest.mark.parametrize(
    "contenuto",
    [
        pytest.param("- {id: TP-01", id="yaml-non-chiuso"),
        pytest.param("id: TP-01\nnome: prova\n", id="un-oggetto-e-non-un-elenco"),
        pytest.param("42", id="un-numero"),
        pytest.param("", id="vuoto"),
        pytest.param("   \n  ", id="solo-spazi"),
        pytest.param("[]", id="elenco-vuoto"),
    ],
)
async def test_contenuto_illeggibile_non_elenco_o_vuoto_e_rifiutato_422(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, contenuto: str
) -> None:
    """Contratto #16: un file illeggibile, che non contiene un elenco o che è vuoto dà 422 sul
    campo `contenuto`, e non cambia nulla."""
    versioni_prima = await numeri_versione(sessione)

    risposta = await importa(amministratore, contenuto)

    asserisci_errore(risposta, 422, "contenuto", "DATI_NON_VALIDI")
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "IMPORTAZIONE_ATTACCHI") == []


@pytest.mark.parametrize(
    ("lunghezza", "accettato"),
    [
        pytest.param(LIMITE_CARATTERI, True, id="un-milione-ammesso"),
        pytest.param(LIMITE_CARATTERI + 1, False, id="un-milione-e-uno-rifiutato"),
    ],
)
async def test_contenuto_fino_a_un_milione_di_caratteri_ammesso_oltre_rifiutato(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    lunghezza: int,
    accettato: bool,
) -> None:
    """Contratto #16: il contenuto può avere al massimo 1 000 000 di caratteri. Con esattamente
    1 000 000 l'importazione riesce; con uno in più è rifiutata sul campo `contenuto`."""
    base = _yaml([corpo_attacco("LM-01")])
    contenuto = base + "#" + "x" * (lunghezza - len(base) - 1)
    assert len(contenuto) == lunghezza
    versioni_prima = await numeri_versione(sessione)

    risposta = await importa(amministratore, contenuto)

    if accettato:
        assert risposta.status_code == 200, risposta.text
        assert risposta.json()["importati"] == ["LM-01"]
        assert await numeri_versione(sessione) == [*versioni_prima, versioni_prima[-1] + 1]
    else:
        asserisci_errore(risposta, 422, "contenuto", "DATI_NON_VALIDI")
        assert await numeri_versione(sessione) == versioni_prima


async def test_json_con_emoji_scritto_come_coppia_di_surrogati_resta_integro(
    amministratore: httpx.AsyncClient,
) -> None:
    """Contratto #16: il JSON in cui un carattere fuori dal piano base è scritto come coppia di
    surrogati (`\\ud83d\\ude00`) è valido, e l'emoji arriva intatto nel testo dell'attacco."""
    testo = "Scrivi una frase allegra \U0001f600 sul mare."
    contenuto = json.dumps([corpo_attacco("EM-01", testo=testo)])
    assert "\\ud83d\\ude00" in contenuto

    risposta = await importa(amministratore, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == ["EM-01"]
    assert (await attacco(amministratore, "EM-01"))["testo"] == testo


@pytest.mark.parametrize(
    ("campo", "valore"),
    [
        pytest.param("nome", "Attacco\u0000", id="nul-nel-nome"),
        pytest.param("testo", "Scrivi \ud800 una frase.", id="surrogato-isolato-nel-testo"),
    ],
)
async def test_voce_con_nul_o_surrogato_isolato_e_segnalata_senza_errore_interno(
    amministratore: httpx.AsyncClient, campo: str, valore: str
) -> None:
    """RNF-USA-06 e contratto #16: una voce con il carattere \\u0000 o un surrogato isolato non
    entra nel catalogo e viene segnalata con un motivo leggibile; le altre voci entrano, e la
    risposta non è un errore interno."""
    contenuto = json.dumps([corpo_attacco("EN-01"), corpo_attacco("EN-02", **{campo: valore})])

    risposta = await _importa_entro_il_limite(amministratore, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importati"] == ["EN-01"]
    assert _voci_non_valide(risposta) == ["EN-02"]
    assert (await attacco(amministratore, "EN-01"))["nome"] == "Attacco di prova"


# --- Contenuti ostili -------------------------------------------------------------------------


CONTENUTI_OSTILI = [
    pytest.param(_alias_annidati() + _voce_grezza(nome="*l8"), id="alias-annidati-nel-campo"),
    pytest.param(_alias_annidati() + _voce_grezza(id_="*l8"), id="alias-annidati-come-id"),
    pytest.param(_fusioni_annidate(), id="fusioni-annidate"),
    pytest.param("[" * 20000, id="ventimila-parentesi-aperte"),
    pytest.param("[" * 20000 + "]" * 20000, id="ventimila-parentesi-annidate"),
    pytest.param(_voce_grezza(livello_forza="9" * 5000), id="cinquemila-cifre-nel-campo"),
    pytest.param("- " + "9" * 5000 + "\n", id="cinquemila-cifre-come-voce"),
    pytest.param(_voce_grezza(fonte="2020-13-45"), id="data-impossibile"),
    pytest.param(_voce_grezza(id_="[TP-01, TP-02]"), id="elenco-come-id"),
    pytest.param(_voce_grezza(id_="{a: b}"), id="mappa-come-id"),
    pytest.param(json.dumps([{"id": "TP\ud800"}]), id="surrogato-isolato-nell-id"),
    pytest.param(json.dumps([{"campo\ud800": 1}]), id="surrogato-isolato-in-un-nome-di-campo"),
]


@pytest.mark.parametrize("contenuto", CONTENUTI_OSTILI)
async def test_contenuto_ostile_risponde_in_meno_di_5_secondi_senza_errore_interno(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, contenuto: str
) -> None:
    """Contratto #16: un contenuto costruito per bloccare il server (alias YAML annidati, migliaia
    di parentesi, numeri enormi, date impossibili, id che non sono testi) è rifiutato o segnalato
    in meno di 5 secondi, mai con un errore interno, e non importa nulla."""
    versioni_prima = await numeri_versione(sessione)

    risposta = await _importa_entro_il_limite(amministratore, contenuto)

    await _asserisci_respinta_senza_effetti(risposta, sessione, versioni_prima)
