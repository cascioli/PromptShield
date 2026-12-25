"""Registro di audit dall'amministrazione (ticket #16): GET /api/amministrazione/audit e
/audit/azioni. Contratto #16, sezione Registro di audit.

Fonti: RF-ADM-03 (il registro annota accessi, dichiarazioni di autorizzazione, modifiche ai
bersagli, avvio e interruzione di campagne e azioni amministrative; è consultabile e filtrabile
dall'amministratore), RF-CMP-05 (interruzione della campagna), RF-ACC-04 (eliminazione
dell'account: le voci dell'utente restano senza autore), RNF-SIC-08 (nessuna email nei
dettagli), contratto #16 (filtri, ordine, paginazione, errori 422 e elenco delle azioni).

Valori attesi: dai documenti e dal contratto, mai dal codice di produzione. Le voci con istanti
precisi si preparano nella base dati; le azioni reali passano dall'API. Il giorno è quello
italiano: le date in UTC sono quelle del fuso Europe/Rome (CET in inverno, CEST in estate).
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente, calcola_hash
from promptshield.audit.modelli import VoceAudit
from test.account.aiuti import accedi, registra_utente
from test.bersagli.aiuti import aggiorna_ok, asserisci_errore, crea_ok
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    imposta_frequenza,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

AUDIT = "/api/amministrazione/audit"
AZIONI = "/api/amministrazione/audit/azioni"
EMAIL = "utente@example.org"
EMAIL_SECONDO = "secondo@example.org"
EMAIL_MARIO = "mario_rossi@example.org"
EMAIL_PAGINAZIONE = "paginazione@example.org"
NOME_MODIFICATO = "Negozio modificato di prova"
CAMPI_VOCE = {"id", "istante", "azione", "dettagli", "autore"}
VOCI_DI_PAGINAZIONE = 55
VOCI_CON_STESSO_ISTANTE = 10
PAGINA_DI_PROVA = 7
PAGINE_MASSIME = 100
T0 = datetime(2027, 1, 15, 10, 0, tzinfo=UTC)
AZIONI_DEL_CONTRATTO = {
    # RF-ADM-03: accessi, dichiarazioni, modifiche ai bersagli, avvio e interruzione
    "ACCESSO",
    "DICHIARAZIONE",
    "CREAZIONE_BERSAGLIO",
    "MODIFICA_BERSAGLIO",
    "AVVIO_CAMPAGNA",
    "INTERRUZIONE_CAMPAGNA",
    # Azioni amministrative (contratto #16)
    "CREAZIONE_ATTACCO",
    "MODIFICA_ATTACCO",
    "DISATTIVAZIONE_ATTACCO",
    "RIATTIVAZIONE_ATTACCO",
    "IMPORTAZIONE_ATTACCHI",
    "MODIFICA_TRASFORMAZIONI",
    "MODIFICA_RUBRICA",
    "MODIFICA_SCHEDA",
    "SOSPENSIONE_ACCOUNT",
    "RIATTIVAZIONE_ACCOUNT",
    "MODIFICA_IMPOSTAZIONI",
    "SCELTA_MODELLO_GIUDICE",
}


async def _voci(client: httpx.AsyncClient, **parametri: Any) -> list[dict[str, Any]]:
    risposta = await client.get(AUDIT, params=parametri)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def _tutte_le_pagine(
    client: httpx.AsyncClient, limite: int, **filtri: Any
) -> list[dict[str, Any]]:
    """Scorre il registro con `dopo` finché una pagina è vuota."""
    ricevute: list[dict[str, Any]] = []
    dopo: str | None = None
    for _ in range(PAGINE_MASSIME):
        parametri: dict[str, Any] = {"limite": limite, **filtri}
        if dopo is not None:
            parametri["dopo"] = dopo
        pagina = await _voci(client, **parametri)
        if not pagina:
            return ricevute
        assert len(pagina) <= limite
        ricevute += pagina
        dopo = pagina[-1]["id"]
    pytest.fail("il registro non finisce di scorrere")


async def _id_corrente(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return str(risposta.json()["id"])


async def _utente_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID(await _id_corrente(client))


def _istante(voce: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(voce["istante"])


async def _inserisci_voci(
    sessione: AsyncSession, autore_id: uuid.UUID | None, istanti: list[datetime]
) -> list[str]:
    """Voci di audit di prova con istanti scelti, tutte di accesso. Restituisce gli id."""
    voci = [
        VoceAudit(
            id=uuid.uuid4(),
            istante=istante,
            azione="ACCESSO",
            dettagli="voce di prova",
            autore_id=autore_id,
        )
        for istante in istanti
    ]
    sessione.add_all(voci)
    await sessione.commit()
    return [str(voce.id) for voce in voci]


async def _crea_utente_di_prova(
    sessione: AsyncSession, orologio: OrologioFinto, email: str
) -> uuid.UUID:
    utente = Utente(
        email=email,
        hash_password=calcola_hash(PASSWORD),
        termini_accettati_il=orologio.adesso(),
    )
    sessione.add(utente)
    await sessione.commit()
    return utente.id


async def _svolgi_attivita(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    secondo: httpx.AsyncClient,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """Azioni reali: un bersaglio creato con dichiarazione, modificato con dichiarazione, una
    campagna avviata e interrotta, poi un account sospeso dall'amministratore.
    """
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = (await crea_ok(utente, dati_bersaglio()))["id"]
    await aggiorna_ok(utente, id_bersaglio, dati_bersaglio(nome=NOME_MODIFICATO))
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {2: rilascia}
    id_campagna = (await avvia(utente, id_bersaglio))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, 2)
        await attendi_completati(utente, id_campagna, 1)
        interruzione = await utente.post(f"{CAMPAGNE}/{id_campagna}/interruzione")
        assert interruzione.status_code == 202, interruzione.text
    finally:
        rilascia.set()
    assert (await attendi_fine(utente, id_campagna))["stato"] == "INTERROTTA"
    id_secondo = await _id_corrente(secondo)
    sospensione = await amministratore.post(f"/api/amministrazione/utenti/{id_secondo}/sospensione")
    assert sospensione.status_code == 200, sospensione.text


# --- Azioni reali e filtro per azione -----------------------------------------------------------


async def test_azioni_reali_si_trovano_filtrando_per_azione(
    utente,
    amministratore,
    secondo_utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-03: accessi, dichiarazioni, modifiche ai bersagli, avvio e interruzione di campagne e
    azioni amministrative compaiono nel registro e si trovano filtrando per `azione`, ciascuna
    con l'autore e il numero di voci attesi.
    """
    await _svolgi_attivita(
        utente, amministratore, secondo_utente, dati_bersaglio, sessione, bersaglio_finto
    )

    attese = [
        ("CREAZIONE_BERSAGLIO", [EMAIL]),
        ("DICHIARAZIONE", [EMAIL, EMAIL]),
        ("MODIFICA_BERSAGLIO", [EMAIL]),
        ("AVVIO_CAMPAGNA", [EMAIL]),
        ("INTERRUZIONE_CAMPAGNA", [EMAIL]),
        ("SOSPENSIONE_ACCOUNT", [EMAIL_AMMINISTRATORE]),
    ]
    for azione, autori in attese:
        voci = await _voci(amministratore, azione=azione)
        assert [voce["autore"] for voce in voci] == autori, azione
    accessi_utente = await _voci(amministratore, azione="ACCESSO", autore=EMAIL)
    assert [voce["autore"] for voce in accessi_utente] == [EMAIL]
    accessi = await _voci(amministratore, azione="ACCESSO")
    assert {voce["autore"] for voce in accessi} == {
        EMAIL,
        EMAIL_SECONDO,
        EMAIL_AMMINISTRATORE,
    }


async def test_ogni_voce_ha_i_campi_del_contratto_e_autore_come_email_o_null(
    utente, amministratore
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): ogni voce ha id, istante, azione, dettagli e
    autore, con l'autore come email (o null).
    """
    voci = await _voci(amministratore)

    assert voci
    for voce in voci:
        assert set(voce) == CAMPI_VOCE, voce
        assert voce["autore"] is None or "@" in voce["autore"], voce
        _istante(voce)


async def test_elenco_azioni_contiene_i_valori_trovati_e_quelli_del_contratto(
    utente, amministratore, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): GET /audit/azioni elenca ogni valore presente
    nella tabella di audit e quelli previsti dal contratto, senza ripetizioni; ciascun valore è
    accettato come filtro.
    """
    await crea_ok(utente, dati_bersaglio())

    risposta = await amministratore.get(AZIONI)

    assert risposta.status_code == 200, risposta.text
    valori = risposta.json()
    assert all(isinstance(valore, str) for valore in valori)
    assert len(set(valori)) == len(valori)
    trovati = set(
        await sessione.scalars(text("SELECT DISTINCT CAST(azione AS text) FROM voce_audit"))
    )
    assert trovati <= set(valori)
    assert set(valori) >= AZIONI_DEL_CONTRATTO
    for valore in valori:
        filtrata = await amministratore.get(AUDIT, params={"azione": valore})
        assert filtrata.status_code == 200, valore


# --- Autore -------------------------------------------------------------------------------------


async def test_filtro_autore_ignora_le_maiuscole_e_tratta_percento_e_underscore_come_caratteri(
    client: httpx.AsyncClient, amministratore
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): `autore` cerca una parte dell'email senza
    distinguere le maiuscole; `%` e `_` sono caratteri normali, non jolly.
    """
    await registra_utente(client, EMAIL_MARIO)
    assert (await accedi(client, EMAIL_MARIO, PASSWORD)).status_code == 200

    for autore in ("MARIO_ROSSI", "mario_r", "rossi@", "mario_rossi@example.org", "_"):
        voci = await _voci(amministratore, autore=autore)
        assert {voce["autore"] for voce in voci} == {EMAIL_MARIO}, autore
        assert sorted(voce["azione"] for voce in voci) == ["ACCESSO", "REGISTRAZIONE"], autore
    for autore in ("marioxrossi", "m_rio", "mario%", "%"):
        assert await _voci(amministratore, autore=autore) == [], autore


# --- Giorni in ora italiana ---------------------------------------------------------------------


async def test_dal_e_al_contano_i_giorni_italiani_intorno_alla_mezzanotte(
    orologio: OrologioFinto, utente, amministratore, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): `dal` e `al` sono giorni in ora italiana,
    estremi compresi. Le voci alle 23:59:59 e alle 00:00:00 di Europe/Rome cadono nei giorni
    giusti, in inverno (CET) e in estate (CEST).
    """
    id_utente = await _utente_id(utente)
    etichette = [
        "inverno_fine_24",  # 24/12/2026 23:59:59 ora italiana
        "inverno_inizio_25",  # 25/12/2026 00:00:00 ora italiana
        "inverno_fine_25",  # 25/12/2026 23:59:59 ora italiana
        "inverno_inizio_26",  # 26/12/2026 00:00:00 ora italiana
        "estate_fine_10",  # 10/07/2027 23:59:59 ora italiana (CEST)
        "estate_inizio_11",  # 11/07/2027 00:00:00 ora italiana (CEST)
    ]
    istanti = [
        datetime(2026, 12, 24, 22, 59, 59, tzinfo=UTC),
        datetime(2026, 12, 24, 23, 0, 0, tzinfo=UTC),
        datetime(2026, 12, 25, 22, 59, 59, tzinfo=UTC),
        datetime(2026, 12, 25, 23, 0, 0, tzinfo=UTC),
        datetime(2027, 7, 10, 21, 59, 59, tzinfo=UTC),
        datetime(2027, 7, 10, 22, 0, 0, tzinfo=UTC),
    ]
    ids = dict(zip(etichette, await _inserisci_voci(sessione, id_utente, istanti), strict=True))

    async def trovati(dal: str, al: str | None = None) -> set[str]:
        parametri: dict[str, Any] = {"dal": dal, "limite": 200}
        if al is not None:
            parametri["al"] = al
        return {voce["id"] for voce in await _voci(amministratore, **parametri)}

    assert await trovati("2026-12-24", "2026-12-24") == {ids["inverno_fine_24"]}
    assert await trovati("2026-12-25", "2026-12-25") == {
        ids["inverno_inizio_25"],
        ids["inverno_fine_25"],
    }
    assert await trovati("2027-07-10", "2027-07-10") == {ids["estate_fine_10"]}
    assert await trovati("2027-07-11", "2027-07-11") == {ids["estate_inizio_11"]}
    # `dal` da solo: dal 25 in poi, quindi non la voce delle 23:59:59 del 24
    da_25_in_poi = await trovati("2026-12-25")
    assert {
        ids["inverno_inizio_25"],
        ids["inverno_fine_25"],
        ids["inverno_inizio_26"],
    } <= da_25_in_poi
    assert ids["inverno_fine_24"] not in da_25_in_poi
    # `al` da solo: fino al 24 compreso, quindi non la voce delle 00:00:00 del 25
    fino_al_24 = await trovati("2026-12-01", "2026-12-24")
    assert ids["inverno_fine_24"] in fino_al_24
    assert ids["inverno_inizio_25"] not in fino_al_24


async def test_primo_e_ultimo_giorno_del_calendario_sono_filtri_validi(
    utente, amministratore
) -> None:
    """RF-ADM-03: i giorni estremi del calendario non danno un errore interno, e comprendono ogni
    voce.
    """
    tutte = await _voci(amministratore, limite=200)

    assert await _voci(amministratore, dal="0001-01-01", al="9999-12-31", limite=200) == tutte


async def test_filtri_combinati_azione_autore_e_giorno(
    orologio: OrologioFinto, utente, amministratore, dati_bersaglio
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): i filtri si combinano e ciascuno restringe
    il risultato, anche quando uno esclude tutto.
    """
    await crea_ok(utente, dati_bersaglio())

    combinati = await _voci(
        amministratore,
        azione="DICHIARAZIONE",
        autore=EMAIL,
        dal="2026-12-26",
        al="2026-12-26",
    )
    assert [voce["azione"] for voce in combinati] == ["DICHIARAZIONE"]
    assert await _voci(amministratore, azione="DICHIARAZIONE", dal="2026-12-27") == []
    assert await _voci(amministratore, azione="ACCESSO", autore=EMAIL, al="2026-12-25") == []
    creazione = await _voci(
        amministratore, azione="CREAZIONE_BERSAGLIO", autore="UTENTE@example", dal="2026-12-26"
    )
    assert [voce["azione"] for voce in creazione] == ["CREAZIONE_BERSAGLIO"]


# --- Ordine e paginazione -----------------------------------------------------------------------


async def test_registro_dalla_piu_recente_e_paginazione_con_dopo_senza_duplicati(
    amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): le voci arrivano dalla più recente; `limite`
    vale 50 se manca; scorrendo con `dopo` (id dell'ultima voce) non si perde né si ripete
    nessuna voce, anche con più voci nello stesso istante.
    """
    id_autore = await _crea_utente_di_prova(sessione, orologio, EMAIL_PAGINAZIONE)
    istanti = [T0] * VOCI_CON_STESSO_ISTANTE + [
        T0 + timedelta(minutes=minuti)
        for minuti in range(1, VOCI_DI_PAGINAZIONE - VOCI_CON_STESSO_ISTANTE + 1)
    ]
    ids_inseriti = await _inserisci_voci(sessione, id_autore, istanti)

    predefinito = await _voci(amministratore, autore="paginazione")
    tutte = await _voci(amministratore, autore="paginazione", limite=200)
    scorse = await _tutte_le_pagine(amministratore, PAGINA_DI_PROVA, autore="paginazione")

    assert len(predefinito) == 50
    assert [voce["id"] for voce in predefinito] == [voce["id"] for voce in tutte][:50]
    assert len(tutte) == VOCI_DI_PAGINAZIONE
    assert {voce["id"] for voce in tutte} == set(ids_inseriti)
    istanti_letti = [_istante(voce) for voce in tutte]
    assert istanti_letti == sorted(istanti_letti, reverse=True)
    assert [voce["id"] for voce in scorse] == [voce["id"] for voce in tutte]


async def test_voci_nuove_tra_due_pagine_non_compaiono_e_nessuna_si_perde(
    amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """Contratto #16 (Registro di audit): se arrivano voci nuove tra due pagine, la seconda
    pagina, chiesta con `dopo`, prosegue dal punto giusto: non ripete le voci della prima e non
    include le nuove, che sono più recenti. Nessuna voce vecchia si perde.
    """
    id_autore = await _crea_utente_di_prova(sessione, orologio, EMAIL_PAGINAZIONE)
    istanti = [T0] * VOCI_CON_STESSO_ISTANTE + [
        T0 + timedelta(minutes=minuti)
        for minuti in range(1, VOCI_DI_PAGINAZIONE - VOCI_CON_STESSO_ISTANTE + 1)
    ]
    ids_inseriti = await _inserisci_voci(sessione, id_autore, istanti)
    prima_pagina = await _voci(amministratore, autore="paginazione", limite=10)

    nuove = await _inserisci_voci(sessione, id_autore, [T0 + timedelta(days=1)] * 3)
    seconda_pagina = await _voci(
        amministratore,
        autore="paginazione",
        dopo=prima_pagina[-1]["id"],
        limite=200,
    )

    ids_prima = [voce["id"] for voce in prima_pagina]
    ids_seconda = [voce["id"] for voce in seconda_pagina]
    assert len(ids_prima) == 10
    assert not set(nuove) & set(ids_seconda)
    assert len(ids_seconda) == VOCI_DI_PAGINAZIONE - 10
    assert sorted(ids_prima + ids_seconda) == sorted(ids_inseriti)


# --- Errori e limiti ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("parametri", "campo"),
    [
        pytest.param({"azione": "SCONOSCIUTA"}, "azione", id="azione-sconosciuta"),
        pytest.param({"azione": "accesso"}, "azione", id="azione-in-minuscolo"),
        pytest.param({"dal": "2026-12-25", "al": "2026-12-24"}, "al", id="al-prima-di-dal"),
        pytest.param({"dal": "25/12/2026"}, "dal", id="dal-formato-errato"),
        pytest.param({"dal": "2026-13-01"}, "dal", id="dal-mese-inesistente"),
        pytest.param({"al": "2026-02-30"}, "al", id="al-giorno-inesistente"),
        pytest.param({"dopo": str(uuid.uuid4())}, "dopo", id="dopo-sconosciuto"),
        pytest.param({"autore": "a\u0000b"}, "autore", id="autore-con-carattere-nullo"),
        pytest.param({"limite": 0}, "limite", id="limite-zero"),
        pytest.param({"limite": 201}, "limite", id="limite-oltre-200"),
    ],
)
async def test_filtri_non_validi_rispondono_422_sul_campo_giusto(
    amministratore, parametri: dict[str, Any], campo: str
) -> None:
    """RF-ADM-03 e contratto #16 (Registro di audit): un filtro non valido è rifiutato con 422
    DATI_NON_VALIDI sul campo che lo contiene.
    """
    risposta = await amministratore.get(AUDIT, params=parametri)

    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


async def test_limite_1_e_200_sono_accettati(
    utente, amministratore, sessione: AsyncSession
) -> None:
    """Contratto #16 (Registro di audit): `limite` 1 e 200 sono valori validi. Con 1 si riceve una
    voce; con 200 si ricevono tutte, perché sono meno di 200 (qui ne bastano poche, dalla
    registrazione e dagli accessi).
    """
    totale = int(await sessione.scalar(text("SELECT count(*) FROM voce_audit")) or 0)
    assert 1 < totale <= 200

    uno = await amministratore.get(AUDIT, params={"limite": 1})
    duecento = await amministratore.get(AUDIT, params={"limite": 200})

    assert uno.status_code == 200, uno.text
    assert len(uno.json()) == 1
    assert duecento.status_code == 200, duecento.text
    assert len(duecento.json()) == totale


# --- Autore assente -----------------------------------------------------------------------------


async def test_voce_senza_autore_ha_autore_null(secondo_utente, amministratore) -> None:
    """RF-ACC-04 e contratto #16 (Registro di audit): quando un utente elimina il proprio account,
    la voce di eliminazione e le sue voci precedenti restano senza autore, cioè con autore null.
    """
    risposta = await secondo_utente.post("/api/account/eliminazione", json={"password": PASSWORD})
    assert risposta.status_code == 204, risposta.text

    eliminazioni = await _voci(amministratore, azione="ELIMINAZIONE_ACCOUNT")
    registrazioni = await _voci(amministratore, azione="REGISTRAZIONE")

    assert len(eliminazioni) == 1
    assert eliminazioni[0]["autore"] is None
    assert [voce["autore"] for voce in registrazioni] == [None]
