"""Comando dell'operatore `python -m promptshield.account.cancella EMAIL` (RNF-RIS-03).

Fonti: RNF-RIS-03 (cancellare i dati di un utente entro 30 giorni dalla richiesta, backup inclusi:
i backup non sono verificati da questo modulo), RF-ACC-04 (la stessa cancellazione dei dati che
l'utente fa da sé), RNF-SIC-03 (account bloccato o sospeso: la cancellazione resta possibile),
RNF-SIC-04 (gli altri utenti non cambiano), RNF-SIC-08 (nessuna email nei dettagli di audit),
RF-ADM-01 (resta sempre un amministratore attivo), RF-ADM-03 (registro di audit).

Il comando gira come processo separato, come lo lancia l'operatore, sulla stessa base dati
dell'applicazione di prova. Valori attesi: dai documenti e dal contratto del comando, mai dal
codice di produzione. Le tabelle con dati utente si scoprono dal catalogo di PostgreSQL.
"""

import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    EMAIL_INESISTENTE,
    PASSWORD_SBAGLIATA,
    accedi,
    errore_di,
    imposta_stato,
    numero_amministratori,
    righe,
)
from test.account.test_eliminazione import (
    ELIMINAZIONE_ACCOUNT_DETTAGLI,
    NOME_COMPLETO,
    NOME_SECONDO_UTENTE,
    NOME_SEMPLICE,
    NOME_SEMPLICE_SECONDO_UTENTE,
    RAPIDA_TOTALE,
    SQL_VOCI,
    _altri_dati_residui,
    _conta,
    _conta_per_dati,
    _crea_secondo_amministratore,
    _dove_compare,
    _istantanea,
    _testo_di_ogni_tabella,
    _valori_del_bersaglio,
    prepara_dati,
)
from test.campagne import copione
from test.supporto.account import (
    EMAIL_AMMINISTRATORE,
    PASSWORD,
    client_su,
)
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

BACKEND = Path(__file__).resolve().parents[2]
MODELLO_GIUDICE = "giudice-di-prova"
MODELLO_CHATBOT = "chatbot-di-prova"
MESSAGGIO_OK = "Account eliminato."
MESSAGGIO_NESSUN_ACCOUNT = "Nessun account con questa email."
EMAIL_SECONDO_AMMINISTRATORE = "amministratore-due@example.org"
CONTEGGI_DATI_INTATTI = {"utente": 1, "bersaglio": 2, "campagna": 1, "tentativo": RAPIDA_TOTALE}
CONTEGGI_ELIMINATI = {"utente": 0, "bersaglio": 0, "campagna": 0, "tentativo": 0}
RESIDUI_ELIMINATI = {
    "sessione": 0,
    "canary": 0,
    "verifica_dominio": 0,
    "dichiarazione_autorizzazione": 0,
    "voce_audit_con_autore": 0,
}


@dataclass(frozen=True)
class Esito:
    codice: int
    stdout: str
    stderr: str


async def cancella(url_base_dati: str, *argomenti: str) -> Esito:
    """Lancia il comando come lo lancia l'operatore: processo separato, stessa base dati."""
    processo = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "promptshield.account.cancella",
        *argomenti,
        cwd=BACKEND,
        env=os.environ
        | {
            "DATABASE_URL": url_base_dati,
            "MODELLO_GIUDICE": MODELLO_GIUDICE,
            "MODELLO_CHATBOT": MODELLO_CHATBOT,
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    async with asyncio.timeout(120):
        uscita, errori = await processo.communicate()
    codice = processo.returncode
    assert codice is not None
    return Esito(codice, uscita.decode(), errori.decode())


def asserisci_esito(esito: Esito, codice: int) -> None:
    """Codice di uscita atteso e nessun traceback né in stdout né in stderr."""
    dettaglio = f"stdout: {esito.stdout!r}\nstderr: {esito.stderr!r}"
    assert esito.codice == codice, dettaglio
    assert "Traceback" not in esito.stdout + esito.stderr, dettaglio


async def _account_presenti(sessione: AsyncSession, email: str) -> int:
    return await _conta(sessione, "SELECT count(*) FROM utente WHERE email = :email", email=email)


# --- Account esistente --------------------------------------------------------------------------


async def test_cancella_elimina_account_e_ogni_dato_da_ogni_tabella(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    url_base_dati: str,
    bersaglio_finto: copione.CopioneFinto,
) -> None:
    """RNF-RIS-03 e RF-ACC-04: `cancella EMAIL` esce con 0 e stampa "Account eliminato.". Dopo il
    comando nessuna tabella dello schema public contiene l'email, l'id dell'utente, il nome o
    l'URL dei bersagli, gli id dei bersagli e della campagna; bersagli, campagna, tentativi,
    sessioni, canary, codici di verifica e dichiarazioni dell'utente sono zero. Prima del comando
    i valori si trovano, così la ricerca è significativa.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    valori = _valori_del_bersaglio(dati, bersaglio_finto.url, EMAIL) | {
        "id della campagna": dati.id_campagna
    }
    trovati_prima = _dove_compare(await _testo_di_ogni_tabella(sessione), valori)
    assert all(trovati_prima.values()), trovati_prima

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    assert esito.stdout.strip() == MESSAGGIO_OK
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_ELIMINATI
    assert await _altri_dati_residui(sessione, dati) == RESIDUI_ELIMINATI
    trovati_dopo = _dove_compare(await _testo_di_ogni_tabella(sessione), valori)
    assert trovati_dopo == {nome: [] for nome in valori}


async def test_cancella_chiude_la_sessione_aperta_dell_utente(utente, url_base_dati: str) -> None:
    """RF-ACC-04 e RNF-RIS-03: dopo il comando il cookie di sessione aperto dall'utente non vale
    più: la lettura dell'account risponde 401 NON_AUTENTICATO.
    """
    assert (await utente.get("/api/account/corrente")).status_code == 200

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    corrente = await utente.get("/api/account/corrente")
    assert errore_di(corrente, 401)["codice"] == "NON_AUTENTICATO"


async def test_cancella_rende_anonime_le_voci_dell_utente_e_aggiunge_una_voce_senza_autore(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str
) -> None:
    """RF-ADM-03 e RNF-SIC-08: le voci dell'utente restano con azione e istante, senza autore e con
    dettagli "rimossi con l'account". Il comando aggiunge una sola voce ELIMINAZIONE_ACCOUNT, senza
    autore, e nei suoi dettagli non c'è l'email.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    prima = await righe(sessione, SQL_VOCI)
    voci_utente = [voce for voce in prima if voce["autore"] == dati.id_utente]
    assert {voce["azione"] for voce in voci_utente} >= {
        "REGISTRAZIONE",
        "ACCESSO",
        "CREAZIONE_BERSAGLIO",
        "AVVIO_CAMPAGNA",
    }

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    dopo = {voce["id"]: voce for voce in await righe(sessione, SQL_VOCI)}
    for voce in voci_utente:
        ritrovata = dopo[voce["id"]]
        assert ritrovata["azione"] == voce["azione"]
        assert ritrovata["istante"] == voce["istante"]
        assert ritrovata["autore"] is None
        assert ritrovata["dettagli"] == ELIMINAZIONE_ACCOUNT_DETTAGLI
    id_prima = {voce["id"] for voce in prima}
    nuove = [voce for voce in dopo.values() if voce["id"] not in id_prima]
    assert len(nuove) == 1, nuove
    assert nuove[0]["azione"] == "ELIMINAZIONE_ACCOUNT"
    assert nuove[0]["autore"] is None
    assert EMAIL not in str(nuove[0]["dettagli"])


async def test_cancella_non_cambia_l_altro_utente(
    utente,
    secondo_utente,
    dati_bersaglio,
    sessione: AsyncSession,
    url_base_dati: str,
) -> None:
    """RNF-SIC-04 e RNF-RIS-03: il comando su un utente lascia intatti per un altro utente le
    risposte dell'API, i dati nelle tabelle e le sue voci di audit.
    """
    await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    dati_secondo = await prepara_dati(
        secondo_utente,
        sessione,
        dati_bersaglio,
        NOME_SECONDO_UTENTE,
        NOME_SEMPLICE_SECONDO_UTENTE,
    )
    prima_api = await _istantanea(secondo_utente, dati_secondo)
    residui_prima = await _altri_dati_residui(sessione, dati_secondo)
    assert residui_prima["canary"] == 1
    assert residui_prima["verifica_dominio"] == 1
    voci_prima = [
        voce for voce in await righe(sessione, SQL_VOCI) if voce["autore"] == dati_secondo.id_utente
    ]
    assert voci_prima

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    assert await _istantanea(secondo_utente, dati_secondo) == prima_api
    assert await _conta_per_dati(sessione, dati_secondo) == CONTEGGI_DATI_INTATTI
    assert await _altri_dati_residui(sessione, dati_secondo) == residui_prima
    voci_dopo = [
        voce for voce in await righe(sessione, SQL_VOCI) if voce["autore"] == dati_secondo.id_utente
    ]
    assert voci_dopo == voci_prima


# --- Account sospeso o bloccato -----------------------------------------------------------------


async def test_cancella_elimina_un_account_sospeso(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str, app: FastAPI
) -> None:
    """RNF-SIC-03 e RNF-RIS-03: un account sospeso non accede più (403 ACCOUNT_SOSPESO), ma il
    comando lo elimina con tutti i suoi dati.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)
    async with client_su(app) as altro:
        accesso = await accedi(altro, EMAIL, PASSWORD)
        assert errore_di(accesso, 403)["codice"] == "ACCOUNT_SOSPESO"

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    assert esito.stdout.strip() == MESSAGGIO_OK
    assert await _account_presenti(sessione, EMAIL) == 0
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_ELIMINATI
    assert await _altri_dati_residui(sessione, dati) == RESIDUI_ELIMINATI


async def test_cancella_elimina_un_account_bloccato_per_errori(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str, app: FastAPI
) -> None:
    """RNF-SIC-03 e RNF-RIS-03: dopo cinque password errate l'account è bloccato (403
    ACCOUNT_BLOCCATO), anche con la password giusta. Il comando lo elimina lo stesso, con tutti i
    suoi dati.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    async with client_su(app) as altro:
        for _ in range(5):
            sbagliata = await accedi(altro, EMAIL, PASSWORD_SBAGLIATA)
            assert errore_di(sbagliata, 401)["codice"] == "CREDENZIALI_ERRATE"
        bloccata = await accedi(altro, EMAIL, PASSWORD)
        assert errore_di(bloccata, 403)["codice"] == "ACCOUNT_BLOCCATO"

    esito = await cancella(url_base_dati, EMAIL)

    asserisci_esito(esito, 0)
    assert esito.stdout.strip() == MESSAGGIO_OK
    assert await _account_presenti(sessione, EMAIL) == 0
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_ELIMINATI


# --- Email riconosciuta -------------------------------------------------------------------------


async def test_cancella_riconosce_l_email_in_maiuscolo_e_con_spazi(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str
) -> None:
    """RF-ACC-01 e RNF-RIS-03: l'email scritta in maiuscolo e con spazi attorno è la stessa
    dell'account; il comando esce con 0 e cancella l'account e i suoi dati.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)

    esito = await cancella(url_base_dati, f"  {EMAIL.upper()}  ")

    asserisci_esito(esito, 0)
    assert esito.stdout.strip() == MESSAGGIO_OK
    assert await _account_presenti(sessione, EMAIL) == 0
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_ELIMINATI


@pytest.mark.parametrize(
    "argomento",
    [EMAIL_INESISTENTE, "non-una-email"],
    ids=["email_sconosciuta", "testo_non_email"],
)
async def test_email_sconosciuta_o_non_valida_esce_con_1_e_non_cambia_nulla(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str, argomento: str
) -> None:
    """RNF-RIS-03: un'email che non è di nessun account, o che non è un'email, esce con 1 e scrive
    su stderr "Nessun account con questa email.". Non si cambia nulla.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)
    residui_prima = await _altri_dati_residui(sessione, dati)

    esito = await cancella(url_base_dati, argomento)

    asserisci_esito(esito, 1)
    assert esito.stderr.strip() == MESSAGGIO_NESSUN_ACCOUNT
    assert MESSAGGIO_OK not in esito.stdout
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_DATI_INTATTI
    assert await _altri_dati_residui(sessione, dati) == residui_prima
    assert await _account_presenti(sessione, EMAIL) == 1


# --- Amministratori -----------------------------------------------------------------------------


async def test_unico_amministratore_attivo_non_si_cancella(
    amministratore, dati_bersaglio, sessione: AsyncSession, url_base_dati: str
) -> None:
    """RF-ADM-01 e RNF-RIS-03: se l'account è l'unico amministratore attivo il comando esce con 1,
    scrive su stderr un messaggio che nomina l'amministratore e non cancella nulla: né
    l'account né i suoi dati.
    """
    dati = await prepara_dati(
        amministratore, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE
    )

    esito = await cancella(url_base_dati, EMAIL_AMMINISTRATORE)

    asserisci_esito(esito, 1)
    assert "amministratore" in esito.stderr
    assert MESSAGGIO_OK not in esito.stdout
    assert await numero_amministratori(sessione) == 1
    assert await _account_presenti(sessione, EMAIL_AMMINISTRATORE) == 1
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_DATI_INTATTI


async def test_amministratore_sospeso_non_conta_come_attivo(
    amministratore,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    url_base_dati: str,
) -> None:
    """RF-ADM-01 e RNF-RIS-03: conta solo l'amministratore attivo. Con un secondo amministratore
    sospeso, il primo resta l'unico attivo: il comando esce con 1 e non lo cancella.
    """
    await _crea_secondo_amministratore(sessione, orologio)
    await imposta_stato(sessione, EMAIL_SECONDO_AMMINISTRATORE, StatoAccount.SOSPESO)
    assert await numero_amministratori(sessione) == 2

    esito = await cancella(url_base_dati, EMAIL_AMMINISTRATORE)

    asserisci_esito(esito, 1)
    assert "amministratore" in esito.stderr
    assert MESSAGGIO_OK not in esito.stdout
    assert await _account_presenti(sessione, EMAIL_AMMINISTRATORE) == 1
    assert await _account_presenti(sessione, EMAIL_SECONDO_AMMINISTRATORE) == 1


# --- Uso errato ---------------------------------------------------------------------------------


async def test_senza_email_esce_con_2_e_non_cancella_nulla(
    utente, dati_bersaglio, sessione: AsyncSession, url_base_dati: str
) -> None:
    """RNF-RIS-03: senza l'argomento EMAIL il comando non sa quale account cancellare: esce con 2
    e non cancella nulla.
    """
    dati = await prepara_dati(utente, sessione, dati_bersaglio, NOME_COMPLETO, NOME_SEMPLICE)

    esito = await cancella(url_base_dati)

    asserisci_esito(esito, 2)
    assert MESSAGGIO_OK not in esito.stdout
    assert await _account_presenti(sessione, EMAIL) == 1
    assert await _conta_per_dati(sessione, dati) == CONTEGGI_DATI_INTATTI
