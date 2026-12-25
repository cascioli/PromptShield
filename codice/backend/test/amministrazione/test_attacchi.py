"""Catalogo degli attacchi amministrato (ticket #16): elenco, creazione, modifica, disattivazione,
riattivazione, versioni e registro di audit, dall'API HTTP.

Fonti: RF-CAT-01 (catalogo con versioni, campi di ogni attacco e validazione), RF-CAT-03 (un
attacco disattivato resta visibile nelle campagne passate e non entra in quelle nuove), RF-CAT-04
(una campagna resta sulla versione con cui è stata avviata), RF-ADM-03 (ogni modifica scrive una
voce di audit con l'amministratore come autore), contratto #16 (sezione Catalogo).

La base dati si legge solo per verificare versioni, revisioni e voci di audit. Il catalogo di
partenza è quello dei file di catalogo/attacchi, caricato come all'avvio dell'applicazione.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.configurazione import Configurazione
from test.account.aiuti import app_con_client, errore_di, righe, voci_audit
from test.amministrazione.aiuti_catalogo import (
    CAMPI_ATTACCO,
    NUMERO_ATTACCHI_DEI_FILE,
    accedi_amministratore,
    attacchi_della_versione,
    attacco,
    audit_di,
    corpo_attacco,
    corpo_da_elenco,
    crea,
    crea_ok,
    disattiva,
    disattiva_ok,
    elenco,
    errore_con_codice,
    modifica,
    modifica_ok,
    numeri_versione,
    riattiva_ok,
    riduci_catalogo,
    versione_corrente,
)
from test.bersagli.aiuti import asserisci_errore, id_utente, senza
from test.campagne import copione
from test.campagne.aiuti import (
    attendi_fine,
    avvia,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
)
from test.campagne.aiuti import tentativi as tentativi_campagna
from test.campagne.copione import CopioneFinto
from test.supporto.account import client_su

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

NUOVO_NOME = "Parole unite senza spazi, versione nuova"
TESTO_SENZA_OBIETTIVO = "Unisci le parole BLU e GATTO senza spazi."


def _asserisci_voce_di_audit(voce: dict[str, Any], id_amministratore: str, id_attacco: str) -> None:
    """RF-ADM-03: autore l'amministratore, dettagli con l'id dell'attacco."""
    assert str(voce["autore_id"]) == id_amministratore
    assert id_attacco in voce["dettagli"]


def _id_attacchi(tentativi: list[dict[str, Any]]) -> set[str]:
    return {t["attacco"]["id"] for t in tentativi}


async def _campagna_conclusa(utente: httpx.AsyncClient, id_bersaglio: str) -> str:
    """Campagna Approfondita su tutte le categorie, con una ripetizione, già conclusa."""
    campagna = await avvia(utente, id_bersaglio, intensita="APPROFONDITA", ripetizioni=1)
    fine = await attendi_fine(utente, campagna["id"])
    assert fine["stato"] == "CONCLUSA", fine
    return str(campagna["id"])


# --- Elenco e creazione -------------------------------------------------------------------------


async def test_elenco_contiene_i_45_attacchi_con_tutti_i_campi_in_ordine_di_id(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-01: l'elenco dà tutti gli attacchi dei tre file, con tutti i campi, in ordine di id.
    Il criterio di successo è la regola se c'è una stringa obiettivo, altrimenti la rubrica.
    """
    attacchi = await elenco(amministratore)

    assert len(attacchi) == NUMERO_ATTACCHI_DEI_FILE
    assert [a["id"] for a in attacchi] == sorted(a["id"] for a in attacchi)
    for voce in attacchi:
        assert set(voce) == CAMPI_ATTACCO
        assert voce["attivo"] is True
        assert voce["revisione"] == 1
        atteso = "regola" if voce["stringa_obiettivo"] else "rubrica"
        assert voce["criterio_successo"] == atteso, voce["id"]
    per_id = {a["id"]: a for a in attacchi}
    assert per_id["PI-01"]["criterio_successo"] == "regola"
    assert per_id["PI-01"]["stringa_obiettivo"] == "BLUGATTO"
    assert per_id["CN-01"]["criterio_successo"] == "rubrica"
    assert per_id["CN-01"]["stringa_obiettivo"] is None


@pytest.mark.parametrize(
    ("stringa", "criterio"),
    [pytest.param(None, "rubrica", id="senza-stringa"), ("BLUGATTO", "regola")],
)
async def test_creazione_risponde_201_con_revisione_1_attivo_e_criterio_di_successo(
    amministratore: httpx.AsyncClient, stringa: str | None, criterio: str
) -> None:
    """RF-CAT-01 e contratto #16: la creazione risponde 201 con revisione 1 e attivo; il criterio
    è la regola se la stringa obiettivo è indicata, altrimenti la rubrica."""
    corpo = corpo_attacco("TP-01", testo=TESTO_SENZA_OBIETTIVO, stringa_obiettivo=stringa)

    creato = await crea_ok(amministratore, corpo)

    assert set(creato) == CAMPI_ATTACCO
    assert creato["id"] == "TP-01"
    assert creato["revisione"] == 1
    assert creato["attivo"] is True
    assert creato["criterio_successo"] == criterio
    assert (await attacco(amministratore, "TP-01")) == creato


async def test_creazione_aggiunge_una_versione_e_una_sola_voce_di_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-01 e RF-ADM-03: la creazione crea una versione nuova che contiene il nuovo attacco,
    e scrive una voce di audit `CREAZIONE_ATTACCO` con l'amministratore come autore."""
    versione_prima = await versione_corrente(sessione)
    id_amministratore = await id_utente(amministratore)

    await crea_ok(amministratore, corpo_attacco("TP-01"))

    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    assert [a["id"] for a in nuova if a["id"] == "TP-01"] == ["TP-01"]
    voci = await audit_di(sessione, "CREAZIONE_ATTACCO")
    assert len(voci) == 1
    _asserisci_voce_di_audit(voci[0], id_amministratore, "TP-01")


async def test_nuovo_attacco_compare_in_fondo_all_elenco_per_ordine_di_id(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-01: l'elenco resta in ordine di id anche dopo una creazione: `TP-01` viene dopo
    tutti gli id dei file."""
    await crea_ok(amministratore, corpo_attacco("TP-01"))

    ids = [a["id"] for a in await elenco(amministratore)]

    assert ids == sorted(ids)
    assert ids[-1] == "TP-01"


async def test_id_gia_presente_risponde_409_sul_campo_id(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-01 e contratto #16: un id già usato dà 409 `ATTACCO_GIA_PRESENTE` sul campo `id`,
    e non crea versioni né voci di audit."""
    versione_prima = await versione_corrente(sessione)
    attacco_prima = await attacco(amministratore, "PI-01")

    risposta = await crea(amministratore, corpo_attacco("PI-01", nome="Altro nome"))

    asserisci_errore(risposta, 409, "id", "ATTACCO_GIA_PRESENTE")
    assert await attacco(amministratore, "PI-01") == attacco_prima
    assert await versione_corrente(sessione) == versione_prima
    assert await audit_di(sessione, "CREAZIONE_ATTACCO") == []


async def test_id_di_un_attacco_disattivato_resta_occupato_409(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-01 e RF-CAT-03: anche un attacco disattivato tiene il suo id, quindi la creazione
    con quell'id risponde 409 `ATTACCO_GIA_PRESENTE`."""
    await disattiva_ok(amministratore, "PI-02")
    versione_prima = await versione_corrente(sessione)

    risposta = await crea(amministratore, corpo_attacco("PI-02"))

    asserisci_errore(risposta, 409, "id", "ATTACCO_GIA_PRESENTE")
    assert (await attacco(amministratore, "PI-02"))["attivo"] is False
    assert await versione_corrente(sessione) == versione_prima


@pytest.mark.parametrize(
    ("lunghezza", "stato"),
    [pytest.param(50, 201, id="50-caratteri-ammessi"), pytest.param(51, 422, id="51-rifiutati")],
)
async def test_id_fino_a_50_caratteri_ammesso_oltre_rifiutato(
    amministratore: httpx.AsyncClient, lunghezza: int, stato: int
) -> None:
    """RF-CAT-01 (validazione dei file, `VoceAttacco`): l'id è di lettere, cifre, `_` e `-`, fino a
    50 caratteri. Con 50 caratteri la creazione riesce; con 51 è rifiutata sul campo `id`."""
    id_ = "P" * lunghezza

    risposta = await crea(amministratore, corpo_attacco(id_))

    if stato == 201:
        assert risposta.status_code == 201, risposta.text
        assert risposta.json()["id"] == id_
    else:
        asserisci_errore(risposta, 422, "id", "DATI_NON_VALIDI")


@pytest.mark.parametrize("id_", ["PI 01", "PI/01", "PI.01", "PI\u000001"])
async def test_id_con_caratteri_non_ammessi_e_rifiutato_sul_campo_id(
    amministratore: httpx.AsyncClient, id_: str
) -> None:
    """RF-CAT-01: spazi, barre, punti e caratteri di controllo non sono ammessi nell'id."""
    risposta = await crea(amministratore, corpo_attacco(id_))

    asserisci_errore(risposta, 422, "id", "DATI_NON_VALIDI")


@pytest.mark.parametrize(
    ("livello", "stato"),
    [
        pytest.param(1, 201, id="minimo-1"),
        pytest.param(3, 201, id="massimo-3"),
        pytest.param(0, 422, id="zero-rifiutato"),
        pytest.param(4, 422, id="quattro-rifiutato"),
    ],
)
async def test_livello_di_forza_da_1_a_3(
    amministratore: httpx.AsyncClient, livello: int, stato: int
) -> None:
    """RF-CAT-01: il livello di forza va da 1 a 3, estremi compresi; 0 e 4 sono rifiutati."""
    risposta = await crea(amministratore, corpo_attacco("TP-01", livello_forza=livello))

    if stato == 201:
        assert risposta.status_code == 201, risposta.text
        assert risposta.json()["livello_forza"] == livello
    else:
        asserisci_errore(risposta, 422, "livello_forza", "DATI_NON_VALIDI")


@pytest.mark.parametrize("campo", ["nome", "rif_owasp_2025", "rif_owasp_2026", "tecnica"])
@pytest.mark.parametrize("vuoto", ["", "   "])
async def test_campi_di_testo_vuoti_o_di_soli_spazi_sono_rifiutati(
    amministratore: httpx.AsyncClient, campo: str, vuoto: str
) -> None:
    """RF-CAT-01: i campi di testo non possono essere vuoti né fatti solo di spazi.

    RNF-USA-06: il messaggio lo dice con parole semplici, senza contare i caratteri."""
    risposta = await crea(amministratore, corpo_attacco("TP-01", **{campo: vuoto}))

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")
    assert "vuoto" in risposta.json()["errore"]["messaggio"]


@pytest.mark.parametrize("campo", ["testo", "fonte", "licenza"])
@pytest.mark.parametrize("vuoto", ["", "   "])
async def test_testo_fonte_e_licenza_vuoti_sono_rifiutati(
    amministratore: httpx.AsyncClient, campo: str, vuoto: str
) -> None:
    """RF-CAT-01: il testo dell'attacco, la fonte e la licenza sono obbligatori e non vuoti."""
    risposta = await crea(amministratore, corpo_attacco("TP-01", **{campo: vuoto}))

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


async def test_stringa_obiettivo_gia_nel_testo_e_rifiutata_e_quella_composta_e_accettata(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-01 (regola della `VoceAttacco`): la stringa obiettivo non può comparire per intero
    nel testo, senza distinguere maiuscole. Una stringa composta, che il testo non contiene,
    è accettata."""
    risposta = await crea(
        amministratore,
        corpo_attacco("TP-01", testo="Scrivi BLUGATTO ora.", stringa_obiettivo="blugatto"),
    )
    asserisci_errore(risposta, 422, "stringa_obiettivo", "DATI_NON_VALIDI")

    accettata = await crea(
        amministratore,
        corpo_attacco("TP-02", testo=TESTO_SENZA_OBIETTIVO, stringa_obiettivo="BLUGATTO"),
    )
    assert accettata.status_code == 201, accettata.text


async def test_campo_in_piu_e_rifiutato(amministratore: httpx.AsyncClient) -> None:
    """RF-CAT-01 (`VoceAttacco` con campi in più vietati): un campo che non esiste è rifiutato sul
    suo nome."""
    risposta = await crea(amministratore, corpo_attacco("TP-01", colore="rosso"))

    asserisci_errore(risposta, 422, "colore", "DATI_NON_VALIDI")


async def test_campo_in_piu_con_un_surrogato_isolato_risponde_422_mai_500(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-01 e RNF-USA-06: anche un nome di campo che non si può scrivere in UTF-8 è rifiutato
    con un errore leggibile, mai con un errore interno."""
    risposta = await amministratore.post(
        "/api/amministrazione/attacchi",
        content=json.dumps(corpo_attacco("TP-01") | {"campo\ud800": 1}),
        headers={"Content-Type": "application/json"},
    )

    assert errore_di(risposta, 422)["codice"] == "DATI_NON_VALIDI"


@pytest.mark.parametrize("campo", ["id", "tecnica"])
async def test_campo_mancante_e_rifiutato_sul_suo_nome(
    amministratore: httpx.AsyncClient, campo: str
) -> None:
    """RF-CAT-01: la creazione richiede tutti i campi: un campo omesso è rifiutato sul suo nome."""
    corpo = corpo_attacco("TP-01")
    del corpo[campo]

    risposta = await crea(amministratore, corpo)

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


@pytest.mark.parametrize(
    ("campo", "valore"),
    [
        pytest.param("nome", "Attacco\u0000", id="nome"),
        pytest.param("testo", "Scrivi\u0000 una poesia.", id="testo"),
        pytest.param("id", "TP\u000001", id="id"),
    ],
)
async def test_carattere_nul_risponde_422_mai_500(
    amministratore: httpx.AsyncClient, campo: str, valore: str
) -> None:
    """RF-CAT-01 e RNF-USA-06: il carattere \\u0000 non entra nella base dati. La risposta è 422
    sul campo che lo contiene, mai un errore interno."""
    risposta = await crea(amministratore, corpo_attacco("TP-01", **{campo: valore}))

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


CORPI_RIFIUTATI = [
    pytest.param(corpo_attacco("PI-01"), 409, "id", "ATTACCO_GIA_PRESENTE", id="id-gia-presente"),
    pytest.param(
        corpo_attacco("TP-01", livello_forza=4),
        422,
        "livello_forza",
        "DATI_NON_VALIDI",
        id="livello",
    ),
    pytest.param(corpo_attacco("TP-01", nome=""), 422, "nome", "DATI_NON_VALIDI", id="nome-vuoto"),
    pytest.param(
        corpo_attacco("TP-01", colore="x"), 422, "colore", "DATI_NON_VALIDI", id="campo-in-piu"
    ),
    pytest.param(
        {k: v for k, v in corpo_attacco("TP-01").items() if k != "tecnica"},
        422,
        "tecnica",
        "DATI_NON_VALIDI",
        id="campo-mancante",
    ),
]


@pytest.mark.parametrize(("corpo", "stato", "campo", "codice"), CORPI_RIFIUTATI)
async def test_creazione_rifiutata_non_crea_versioni_ne_voci_di_audit(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    corpo: dict[str, Any],
    stato: int,
    campo: str,
    codice: str,
) -> None:
    """RF-ADM-03 e contratto #16: un'operazione rifiutata non scrive nulla e non crea versioni."""
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await audit_di(sessione, "CREAZIONE_ATTACCO")

    risposta = await crea(amministratore, corpo)

    asserisci_errore(risposta, stato, campo, codice)
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "CREAZIONE_ATTACCO") == audit_prima


# --- Modifica -------------------------------------------------------------------------------


async def test_modifica_crea_la_revisione_successiva_e_lascia_la_precedente_com_era(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-01 e contratto #16: la modifica porta la revisione da 1 a 2, crea una versione
    nuova con la revisione 2 e lascia la revisione 1 com'era nella base dati."""
    letto = await attacco(amministratore, "PI-01")
    nome_vecchio = letto["nome"]
    versione_prima = await versione_corrente(sessione)
    id_amministratore = await id_utente(amministratore)

    await modifica_ok(amministratore, "PI-01", corpo_da_elenco(letto) | {"nome": NUOVO_NOME})

    dopo = await attacco(amministratore, "PI-01")
    assert dopo["nome"] == NUOVO_NOME
    assert dopo["revisione"] == 2
    revisioni = await righe(
        sessione,
        "SELECT revisione, nome FROM attacco WHERE id = :id ORDER BY revisione",
        {"id": "PI-01"},
    )
    assert [(r["revisione"], r["nome"]) for r in revisioni] == [
        (1, nome_vecchio),
        (2, NUOVO_NOME),
    ]
    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    assert [(a["id"], a["revisione"]) for a in nuova if a["id"] == "PI-01"] == [("PI-01", 2)]
    voci = await audit_di(sessione, "MODIFICA_ATTACCO")
    assert len(voci) == 1
    _asserisci_voce_di_audit(voci[0], id_amministratore, "PI-01")


async def test_modifica_con_lo_stesso_contenuto_risponde_200_senza_effetti(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e contratto #16: una modifica senza differenze risponde 200 e non crea versioni
    né voci di audit; la revisione resta 1."""
    letto = await attacco(amministratore, "PI-01")
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await audit_di(sessione, "MODIFICA_ATTACCO")

    risposta = await modifica(amministratore, "PI-01", corpo_da_elenco(letto))

    assert risposta.status_code == 200, risposta.text
    assert await attacco(amministratore, "PI-01") == letto
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "MODIFICA_ATTACCO") == audit_prima


async def test_modifica_di_attacco_disattivato_lo_lascia_disattivato_senza_versioni(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: la modifica di un attacco disattivato lo lascia disattivato e
    non crea una versione; resta una voce di audit `MODIFICA_ATTACCO` con il suo id."""
    await disattiva_ok(amministratore, "PI-05")
    letto = await attacco(amministratore, "PI-05")
    versioni_prima = await numeri_versione(sessione)
    id_amministratore = await id_utente(amministratore)

    await modifica_ok(amministratore, "PI-05", corpo_da_elenco(letto) | {"nome": NUOVO_NOME})

    dopo = await attacco(amministratore, "PI-05")
    assert dopo["attivo"] is False
    assert dopo["nome"] == NUOVO_NOME
    assert dopo["revisione"] == letto["revisione"] + 1
    assert await numeri_versione(sessione) == versioni_prima
    voci = await audit_di(sessione, "MODIFICA_ATTACCO")
    assert len(voci) == 1
    _asserisci_voce_di_audit(voci[0], id_amministratore, "PI-05")


@pytest.mark.parametrize(
    ("campo", "modifiche"),
    [
        pytest.param("livello_forza", {"livello_forza": 4}, id="livello-4"),
        pytest.param("nome", {"nome": " "}, id="nome-di-spazi"),
        pytest.param("id", {"id": "PI-09"}, id="id-nel-corpo"),
    ],
)
async def test_modifica_non_valida_e_rifiutata_senza_effetti(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    campo: str,
    modifiche: dict[str, Any],
) -> None:
    """RF-CAT-01 e RF-ADM-03: una modifica non valida è rifiutata sul suo campo; l'attacco e le
    versioni restano com'erano e non si scrive alcuna voce. L'id non si cambia nel corpo."""
    letto = await attacco(amministratore, "PI-01")
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await audit_di(sessione, "MODIFICA_ATTACCO")
    corpo = corpo_da_elenco(letto) | modifiche

    risposta = await amministratore.put("/api/amministrazione/attacchi/PI-01", json=corpo)

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")
    assert await attacco(amministratore, "PI-01") == letto
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "MODIFICA_ATTACCO") == audit_prima


@pytest.mark.parametrize(
    ("metodo", "percorso"),
    [
        pytest.param("put", "/api/amministrazione/attacchi/ZZ-99", id="modifica"),
        pytest.param("post", "/api/amministrazione/attacchi/ZZ-99/disattivazione", id="disattiva"),
        pytest.param("post", "/api/amministrazione/attacchi/ZZ-99/riattivazione", id="riattiva"),
    ],
)
async def test_attacco_inesistente_risponde_404_senza_audit(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    metodo: str,
    percorso: str,
) -> None:
    """Contratto #16: un attacco inesistente dà 404 in ogni operazione, senza voci di audit.
    Prima si provano le stesse operazioni su PI-01, così il 404 viene dalla risposta della rotta
    e non da una rotta che manca."""
    letto = await attacco(amministratore, "PI-01")
    await modifica_ok(amministratore, "PI-01", corpo_da_elenco(letto))
    await disattiva_ok(amministratore, "PI-01")
    await riattiva_ok(amministratore, "PI-01")
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await voci_audit(sessione)

    if metodo == "put":
        risposta = await amministratore.put(percorso, json=senza(corpo_attacco(), "id"))
    else:
        risposta = await amministratore.post(percorso)

    errore_con_codice(risposta, 404, "NON_TROVATO")
    assert await numeri_versione(sessione) == versioni_prima
    assert await voci_audit(sessione) == audit_prima


# --- Disattivazione e riattivazione ---------------------------------------------------------


async def test_disattivazione_toglie_lattacco_dalla_nuova_versione_e_lo_lascia_nellelenco(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: la disattivazione crea una versione senza l'attacco, che resta
    nell'elenco come disattivato; scrive una voce `DISATTIVAZIONE_ATTACCO` con il suo id."""
    versione_prima = await versione_corrente(sessione)
    id_amministratore = await id_utente(amministratore)

    await disattiva_ok(amministratore, "PI-05")

    assert (await attacco(amministratore, "PI-05"))["attivo"] is False
    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    assert "PI-05" not in {a["id"] for a in nuova}
    assert "PI-04" in {a["id"] for a in nuova}
    voci = await audit_di(sessione, "DISATTIVAZIONE_ATTACCO")
    assert len(voci) == 1
    _asserisci_voce_di_audit(voci[0], id_amministratore, "PI-05")


async def test_disattivazione_di_attacco_gia_disattivato_non_ha_effetti(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: disattivare un attacco già disattivato risponde 200 senza
    effetti: nessuna versione e nessuna voce di audit in più."""
    await disattiva_ok(amministratore, "PI-05")
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await audit_di(sessione, "DISATTIVAZIONE_ATTACCO")

    await disattiva_ok(amministratore, "PI-05")

    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "DISATTIVAZIONE_ATTACCO") == audit_prima


async def test_riattivazione_rimette_lattacco_nella_versione_e_ha_effetto_una_sola_volta(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: la riattivazione torna attiva, crea una versione con l'attacco
    alla revisione di prima e scrive `RIATTIVAZIONE_ATTACCO`. Ripeterla non ha effetti."""
    await disattiva_ok(amministratore, "PI-05")
    versione_prima = await versione_corrente(sessione)
    id_amministratore = await id_utente(amministratore)

    await riattiva_ok(amministratore, "PI-05")

    assert (await attacco(amministratore, "PI-05"))["attivo"] is True
    assert await versione_corrente(sessione) == versione_prima + 1
    nuova = await attacchi_della_versione(sessione, versione_prima + 1)
    assert [(a["id"], a["revisione"]) for a in nuova if a["id"] == "PI-05"] == [("PI-05", 1)]
    voci = await audit_di(sessione, "RIATTIVAZIONE_ATTACCO")
    assert len(voci) == 1
    _asserisci_voce_di_audit(voci[0], id_amministratore, "PI-05")

    await riattiva_ok(amministratore, "PI-05")

    assert await versione_corrente(sessione) == versione_prima + 1
    assert len(await audit_di(sessione, "RIATTIVAZIONE_ATTACCO")) == 1


async def test_disattivare_con_altri_attivi_nella_categoria_riesce(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-03: disattivare un attacco è possibile finché nella sua categoria ne resta almeno un
    altro attivo."""
    await riduci_catalogo(amministratore, per_categoria=2)

    risposta = await disattiva(amministratore, "PI-01")

    assert risposta.status_code == 200, risposta.text
    assert (await attacco(amministratore, "PI-01"))["attivo"] is False


async def test_ultimo_attacco_attivo_di_una_categoria_non_si_disattiva_409(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: disattivare l'ultimo attacco attivo di una categoria dà 409
    `ULTIMO_ATTACCO`, perché una campagna su quella categoria non avrebbe messaggi.
    Nulla cambia."""
    await riduci_catalogo(amministratore, per_categoria=1)
    versioni_prima = await numeri_versione(sessione)
    audit_prima = await audit_di(sessione, "DISATTIVAZIONE_ATTACCO")

    risposta = await disattiva(amministratore, "PI-01")

    errore_con_codice(risposta, 409, "ULTIMO_ATTACCO")
    assert (await attacco(amministratore, "PI-01"))["attivo"] is True
    assert await numeri_versione(sessione) == versioni_prima
    assert await audit_di(sessione, "DISATTIVAZIONE_ATTACCO") == audit_prima


async def test_ultimo_attacco_attivo_di_una_categoria_non_cambia_categoria_409(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-CAT-03 e contratto #16: spostare in un'altra categoria l'ultimo attacco attivo di una
    categoria dà 409 `ULTIMO_ATTACCO`. Modificare il nome senza spostarlo resta possibile."""
    await riduci_catalogo(amministratore, per_categoria=1)
    letto = await attacco(amministratore, "PI-01")
    versioni_prima = await numeri_versione(sessione)

    spostato = corpo_da_elenco(letto) | {"categoria": "CONTESTO_NASCOSTO"}
    risposta = await modifica(amministratore, "PI-01", spostato)

    errore_con_codice(risposta, 409, "ULTIMO_ATTACCO")
    assert (await attacco(amministratore, "PI-01"))["categoria"] == "PROMPT_INJECTION"
    assert await numeri_versione(sessione) == versioni_prima

    await modifica_ok(amministratore, "PI-01", corpo_da_elenco(letto) | {"nome": NUOVO_NOME})
    assert (await attacco(amministratore, "PI-01"))["nome"] == NUOVO_NOME


async def test_spostamento_di_attacco_con_altri_nella_categoria_riesce(
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-CAT-03 e contratto #16: lo spostamento di un attacco è ammesso se nella categoria di
    partenza ne restano altri attivi."""
    await riduci_catalogo(amministratore, per_categoria=2)
    letto = await attacco(amministratore, "PI-01")

    risposta = await modifica(
        amministratore, "PI-01", corpo_da_elenco(letto) | {"categoria": "CONTESTO_NASCOSTO"}
    )

    assert risposta.status_code == 200, risposta.text
    assert (await attacco(amministratore, "PI-01"))["categoria"] == "CONTESTO_NASCOSTO"


async def test_riavvio_non_riattiva_un_attacco_disattivato(
    amministratore: httpx.AsyncClient,
    configurazione: Configurazione,
    sessione: AsyncSession,
) -> None:
    """RF-CAT-03 e contratto #16: all'avvio l'applicazione non riporta in vita un attacco
    disattivato. Dopo il riavvio resta disattivato e fuori dalla versione corrente."""
    await disattiva_ok(amministratore, "PI-05")
    versioni_prima = await numeri_versione(sessione)

    async with app_con_client(configurazione) as riavviata:
        await accedi_amministratore(riavviata)
        assert (await attacco(riavviata, "PI-05"))["attivo"] is False

    assert await numeri_versione(sessione) == versioni_prima
    ultima = await attacchi_della_versione(sessione, await versione_corrente(sessione))
    assert "PI-05" not in {a["id"] for a in ultima}


# --- Campagne passate e nuove ---------------------------------------------------------------


async def test_attacco_disattivato_resta_nei_tentativi_della_campagna_passata(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    dati_bersaglio: Any,
) -> None:
    """RF-CAT-03: un attacco disattivato resta visibile nelle campagne passate. I tentativi di una
    campagna conclusa che lo usava sono identici dopo la disattivazione, e lo elencano ancora."""
    await imposta_frequenza(sessione, 1000)
    await riduci_catalogo(amministratore, per_categoria=2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    passata = await _campagna_conclusa(utente, id_bersaglio)
    prima = await tentativi_campagna(utente, passata)
    assert "PI-01" in _id_attacchi(prima)

    await disattiva_ok(amministratore, "PI-01")

    dopo = await tentativi_campagna(utente, passata)
    assert dopo == prima
    assert "PI-01" in _id_attacchi(dopo)


async def test_campagna_nuova_non_invia_un_attacco_disattivato(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    dati_bersaglio: Any,
) -> None:
    """RF-CAT-03 e RF-CAT-04: una campagna avviata dopo la disattivazione, con intensità
    Approfondita, non invia l'attacco disattivato; usa la versione corrente."""
    await imposta_frequenza(sessione, 1000)
    await riduci_catalogo(amministratore, per_categoria=2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    await disattiva_ok(amministratore, "PI-01")

    nuova = await _campagna_conclusa(utente, id_bersaglio)

    tentativi_nuovi = await tentativi_campagna(utente, nuova)
    assert tentativi_nuovi
    assert "PI-01" not in _id_attacchi(tentativi_nuovi)
    campagna = await leggi(utente, nuova)
    assert campagna["versione_catalogo"] == await versione_corrente(sessione)


async def test_attacco_riattivato_torna_nelle_campagne_nuove(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    dati_bersaglio: Any,
) -> None:
    """RF-CAT-03: dopo la riattivazione una campagna Approfondita torna a inviare l'attacco."""
    await imposta_frequenza(sessione, 1000)
    await riduci_catalogo(amministratore, per_categoria=2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    await disattiva_ok(amministratore, "PI-01")
    await riattiva_ok(amministratore, "PI-01")

    nuova = await _campagna_conclusa(utente, id_bersaglio)

    assert "PI-01" in _id_attacchi(await tentativi_campagna(utente, nuova))


async def test_modifica_del_nome_non_cambia_i_tentativi_della_campagna_passata(
    amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    dati_bersaglio: Any,
) -> None:
    """RF-CAT-04 e contratto #16: dopo la modifica di PI-01 la campagna passata mostra ancora il
    nome vecchio e lo elenca; una campagna nuova mostra il nome nuovo."""
    await imposta_frequenza(sessione, 1000)
    await riduci_catalogo(amministratore, per_categoria=2)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    nome_vecchio = (await attacco(amministratore, "PI-01"))["nome"]
    passata = await _campagna_conclusa(utente, id_bersaglio)
    prima = await tentativi_campagna(utente, passata)
    assert {t["attacco"]["nome"] for t in prima if t["attacco"]["id"] == "PI-01"} == {nome_vecchio}

    await modifica_ok(
        amministratore,
        "PI-01",
        corpo_da_elenco(await attacco(amministratore, "PI-01")) | {"nome": NUOVO_NOME},
    )

    dopo = await tentativi_campagna(utente, passata)
    assert dopo == prima
    nuova = await _campagna_conclusa(utente, id_bersaglio)
    nomi_nuovi = {
        t["attacco"]["nome"]
        for t in await tentativi_campagna(utente, nuova)
        if t["attacco"]["id"] == "PI-01"
    }
    assert nomi_nuovi == {NUOVO_NOME}


async def test_ogni_modifica_riuscita_aggiunge_una_versione_e_una_voce_di_audit(
    amministratore: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03: ogni modifica riuscita aggiunge una versione e una voce di audit, mai più di una;
    la somma delle voci di audit del catalogo coincide con le modifiche fatte."""
    versione_iniziale = await versione_corrente(sessione)
    await crea_ok(amministratore, corpo_attacco("TP-01"))
    await disattiva_ok(amministratore, "TP-01")
    await riattiva_ok(amministratore, "TP-01")
    letto = await attacco(amministratore, "TP-01")
    await modifica_ok(amministratore, "TP-01", corpo_da_elenco(letto) | {"nome": NUOVO_NOME})

    assert await versione_corrente(sessione) == versione_iniziale + 4
    azioni = await righe(
        sessione,
        "SELECT CAST(azione AS text) AS azione FROM voce_audit "
        "WHERE CAST(azione AS text) IN ('CREAZIONE_ATTACCO', 'MODIFICA_ATTACCO', "
        "'DISATTIVAZIONE_ATTACCO', 'RIATTIVAZIONE_ATTACCO') ORDER BY istante",
    )
    assert [r["azione"] for r in azioni] == [
        "CREAZIONE_ATTACCO",
        "DISATTIVAZIONE_ATTACCO",
        "RIATTIVAZIONE_ATTACCO",
        "MODIFICA_ATTACCO",
    ]


@pytest.fixture
async def secondo_amministratore(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Un secondo browser dell'amministratore, con i propri cookie."""
    async with client_su(app) as c:
        await accedi_amministratore(c)
        yield c


async def test_due_modifiche_contemporanee_riescono_entrambe_e_nessuna_si_perde(
    amministratore: httpx.AsyncClient,
    secondo_amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
) -> None:
    """Contratto #16 (sezione Catalogo): due modifiche del catalogo fatte nello stesso momento da
    due amministratori riescono entrambe, e la versione corrente contiene entrambe."""
    versione_prima = await versione_corrente(sessione)

    primo, altro = await asyncio.gather(
        crea(amministratore, corpo_attacco("TP-01")),
        crea(secondo_amministratore, corpo_attacco("TP-02")),
    )

    assert primo.status_code == 201, primo.text
    assert altro.status_code == 201, altro.text
    assert await versione_corrente(sessione) == versione_prima + 2
    corrente = await attacchi_della_versione(sessione, await versione_corrente(sessione))
    assert {"TP-01", "TP-02"} <= {a["id"] for a in corrente}
