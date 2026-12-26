"""Accesso e uscita (UC-02): RF-ACC-02, RNF-SIC-02, RNF-SIC-03, RF-ADM-01, RNF-USA-06.

Accesso con email e password, cookie di sessione protetto, uscita che invalida la sessione sul
server, messaggio generico per email inesistente e password errata, blocco dopo cinque errori in
dieci minuti (finestra scorrevole) per quindici minuti, account sospeso.
"""

import asyncio

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    EMAIL_INESISTENTE,
    EMAIL_SECONDO,
    NOME_COOKIE,
    PASSWORD_SBAGLIATA,
    accedi,
    attributi_cookie,
    contenuto_account,
    errore_di,
    imposta_stato,
    registra_utente,
    valore_cookie,
)
from test.supporto.account import PASSWORD, client_su
from test.supporto.orologio import OrologioFinto


async def _fallisci(client: httpx.AsyncClient, email: str = EMAIL) -> None:
    """Un accesso con password errata, che deve rispondere CREDENZIALI_ERRATE."""
    risposta = await accedi(client, email, PASSWORD_SBAGLIATA)
    assert errore_di(risposta, 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_accesso_riuscito_risponde_200_con_id_email_e_ruolo(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-02: con email e password corrette l'accesso risponde 200 con id, email e ruolo."""
    id_utente = await registra_utente(client)

    risposta = await accedi(client, EMAIL)

    assert risposta.status_code == 200
    corpo = risposta.json()
    assert set(corpo) == {"id", "email", "ruolo"}
    assert corpo["id"] == id_utente
    assert corpo["email"] == EMAIL
    assert corpo["ruolo"] == "UTENTE"


async def test_cookie_di_sessione_ha_httponly_secure_samesite_strict_e_path_radice(
    client: httpx.AsyncClient,
) -> None:
    """RNF-SIC-02 e contratto #4: il cookie `__Host-sessione` è HttpOnly, Secure,
    SameSite=Strict, con Path=/.
    """
    await registra_utente(client)

    risposta = await accedi(client, EMAIL)

    attributi = attributi_cookie(risposta)
    assert "httponly" in attributi
    assert "secure" in attributi
    assert attributi["samesite"].lower() == "strict"
    assert attributi.get("path") == "/"


async def test_corrente_restituisce_l_utente_della_sessione(client: httpx.AsyncClient) -> None:
    """RF-ACC-02: con la sessione attiva GET /corrente risponde 200 con lo stesso corpo
    dell'accesso.
    """
    await registra_utente(client)
    accesso = await accedi(client, EMAIL)

    corrente = await client.get("/api/account/corrente")

    assert corrente.status_code == 200
    assert set(corrente.json()) == {"id", "email", "ruolo"}
    assert corrente.json() == accesso.json()


async def test_base_dati_non_contiene_il_valore_del_cookie(
    app: FastAPI, sessione: AsyncSession
) -> None:
    """RNF-SIC-02 (ispezione della base dati): la sessione è salvata, ma il valore del cookie non
    compare in nessuna colonna di utente, sessione e voce_audit.
    """
    async with client_su(app) as client:
        await registra_utente(client)
        accesso = await accedi(client, EMAIL)
    valore = valore_cookie(accesso)

    numero_sessioni = await sessione.scalar(text("SELECT count(*) FROM sessione"))
    assert numero_sessioni == 1
    contenuto = await contenuto_account(sessione)
    assert valore not in contenuto
    # Le colonne binarie sono lette in esadecimale
    assert valore.encode().hex() not in contenuto


async def test_password_errata_e_email_inesistente_hanno_stessa_risposta(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-02 e RNF-USA-06: password errata ed email inesistente danno lo stesso stato e lo
    stesso corpo, byte per byte, e non rivelano quali email sono registrate.
    """
    await registra_utente(client)

    password_errata = await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    email_inesistente = await accedi(client, EMAIL_INESISTENTE, PASSWORD_SBAGLIATA)

    assert password_errata.status_code == 401
    assert email_inesistente.status_code == 401
    assert password_errata.content == email_inesistente.content
    assert errore_di(password_errata, 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_uscita_invalida_la_sessione_sul_server(app: FastAPI) -> None:
    """RF-ACC-02 (terminare la sessione): dopo l'uscita il cookie vecchio, riproposto da un altro
    client, risponde 401. Prima dell'uscita lo stesso cookie funzionava.
    """
    async with client_su(app) as primo, client_su(app) as altro:
        await registra_utente(primo)
        valore = valore_cookie(await accedi(primo, EMAIL))
        intestazioni = {"Cookie": f"{NOME_COOKIE}={valore}"}
        assert (await altro.get("/api/account/corrente", headers=intestazioni)).status_code == 200

        uscita = await primo.post("/api/account/uscita")

        assert uscita.status_code == 204
        riproposto = await altro.get("/api/account/corrente", headers=intestazioni)
        assert errore_di(riproposto, 401)["codice"] == "NON_AUTENTICATO"


async def test_due_sessioni_dello_stesso_utente_sono_indipendenti(app: FastAPI) -> None:
    """RF-ACC-02: due accessi dello stesso utente danno due sessioni. L'uscita da una lascia
    l'altra attiva.
    """
    async with client_su(app) as primo, client_su(app) as secondo:
        await registra_utente(primo)
        assert (await accedi(primo, EMAIL)).status_code == 200
        assert (await accedi(secondo, EMAIL)).status_code == 200

        assert (await primo.post("/api/account/uscita")).status_code == 204

        dopo_uscita = await primo.get("/api/account/corrente")
        assert errore_di(dopo_uscita, 401)["codice"] == "NON_AUTENTICATO"
        assert (await secondo.get("/api/account/corrente")).status_code == 200


async def test_uscita_senza_sessione_risponde_401(client: httpx.AsyncClient) -> None:
    """RF-ACC-02: POST /uscita senza sessione valida risponde 401 NON_AUTENTICATO."""
    risposta = await client.post("/api/account/uscita")

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_cinque_errori_in_dieci_minuti_bloccano_l_account(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: i primi cinque errori rispondono CREDENZIALI_ERRATE; poi, anche con la
    password giusta, l'account è bloccato con 403 ACCOUNT_BLOCCATO.
    """
    await registra_utente(client)

    for _ in range(5):
        await _fallisci(client)

    risposta = await accedi(client, EMAIL)
    assert errore_di(risposta, 403)["codice"] == "ACCOUNT_BLOCCATO"


async def test_cinque_errori_a_due_minuti_di_distanza_bloccano_l_account(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: cinque errori a 0, 2, 4, 6 e 8 minuti, nei dieci minuti, bloccano l'account:
    con la password giusta si riceve 403 ACCOUNT_BLOCCATO.
    """
    await registra_utente(client)
    for indice in range(5):
        if indice:
            orologio.avanza(minutes=2)
        await _fallisci(client)

    risposta = await accedi(client, EMAIL)

    assert errore_di(risposta, 403)["codice"] == "ACCOUNT_BLOCCATO"


async def test_cinque_errori_fino_a_9_minuti_e_59_secondi_bloccano_l_account(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: cinque errori a 0, 2 min 24 s, 4 min 48 s, 7 min 12 s e 9 min 59 s, cioè tutti
    entro dieci minuti, bloccano l'account: 403 ACCOUNT_BLOCCATO.
    """
    await registra_utente(client)
    for secondi in (0, 144, 144, 144, 167):
        orologio.avanza(seconds=secondi)
        await _fallisci(client)

    risposta = await accedi(client, EMAIL)

    assert errore_di(risposta, 403)["codice"] == "ACCOUNT_BLOCCATO"


async def test_quattro_errori_non_bloccano(client: httpx.AsyncClient) -> None:
    """RNF-SIC-03: quattro errori in dieci minuti non bloccano: con la password giusta si accede."""
    await registra_utente(client)

    for _ in range(4):
        await _fallisci(client)

    assert (await accedi(client, EMAIL)).status_code == 200


async def test_blocco_dura_quindici_minuti_con_il_confine_esatto(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: a 14 min 59 s dal blocco l'account è ancora bloccato; a 15 min 1 s è libero."""
    await registra_utente(client)
    for _ in range(5):
        await _fallisci(client)

    orologio.avanza(minutes=14, seconds=59)
    ancora_bloccato = await accedi(client, EMAIL)
    assert errore_di(ancora_bloccato, 403)["codice"] == "ACCOUNT_BLOCCATO"

    orologio.avanza(seconds=2)
    libero = await accedi(client, EMAIL)
    assert libero.status_code == 200


async def test_messaggio_di_blocco_indica_da_quando_riprovare(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RF-ACC-02 e UC-02 2a: il blocco dice quando riprovare. Il tempo simulato parte dalle 09:00
    UTC; lo sblocco è alle 09:15 UTC, cioè alle 10:15 a Roma (UTC+1 a dicembre).
    """
    await registra_utente(client)
    for _ in range(5):
        await _fallisci(client)

    risposta = await accedi(client, EMAIL)

    errore = errore_di(risposta, 403)
    assert errore["codice"] == "ACCOUNT_BLOCCATO"
    assert "10:15" in errore["messaggio"]
    assert "09:15" not in errore["messaggio"]


async def test_errori_distribuiti_su_piu_di_dieci_minuti_non_bloccano(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: un errore ogni tre minuti (0, 3, 6, 9, 12) non blocca: nella finestra di dieci
    minuti ce ne sono quattro. Con la password giusta si accede.
    """
    await registra_utente(client)
    for indice in range(5):
        if indice:
            orologio.avanza(minutes=3)
        await _fallisci(client)

    assert (await accedi(client, EMAIL)).status_code == 200


async def test_finestra_scorrevole_blocca_cinque_errori_in_due_minuti_e_mezzo(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: errori a 0, 9, 9.5, 10.5, 11 e 11.5 minuti. A 11.5 min ce ne sono cinque negli
    ultimi dieci minuti (9, 9.5, 10.5, 11, 11.5): l'account si blocca. Il primo errore, a 0 min,
    è uscito dalla finestra.
    """
    await registra_utente(client)
    intervalli_in_secondi = (0, 540, 30, 60, 30, 30)
    for intervallo in intervalli_in_secondi:
        orologio.avanza(seconds=intervallo)
        await _fallisci(client)

    risposta = await accedi(client, EMAIL)
    assert errore_di(risposta, 403)["codice"] == "ACCOUNT_BLOCCATO"


async def test_quattro_errori_in_finestra_con_il_quinto_a_undici_minuti_non_bloccano(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: errori a 0, 9, 9.5, 10.5 e 11 minuti. A 11 min la finestra di dieci minuti
    contiene quattro errori (9, 9.5, 10.5, 11): nessun blocco, con la password giusta si accede.
    """
    await registra_utente(client)
    for intervallo in (0, 540, 30, 60, 30):
        orologio.avanza(seconds=intervallo)
        await _fallisci(client)

    assert (await accedi(client, EMAIL)).status_code == 200


async def test_successo_azzera_il_contatore_degli_errori(client: httpx.AsyncClient) -> None:
    """RNF-SIC-03: un accesso riuscito azzera gli errori. Quattro errori, un successo, altri
    quattro errori e un successo: nessun blocco.
    """
    await registra_utente(client)

    for _ in range(4):
        await _fallisci(client)
    assert (await accedi(client, EMAIL)).status_code == 200
    for _ in range(4):
        await _fallisci(client)

    assert (await accedi(client, EMAIL)).status_code == 200


async def test_tentativi_durante_il_blocco_non_lo_prolungano(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: durante il blocco ogni tentativo è rifiutato con 403 ACCOUNT_BLOCCATO, anche
    con la password errata. A dieci minuti dal blocco l'account si sblocca comunque a 15 minuti
    dal blocco, cioè dopo altri cinque minuti e un secondo.
    """
    await registra_utente(client)
    for _ in range(5):
        await _fallisci(client)

    orologio.avanza(minutes=10)
    durante_blocco = await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    assert errore_di(durante_blocco, 403)["codice"] == "ACCOUNT_BLOCCATO"

    orologio.avanza(minutes=5, seconds=1)
    assert (await accedi(client, EMAIL)).status_code == 200


async def test_dopo_il_blocco_il_conteggio_riparte_da_zero(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: finito il blocco si riparte da zero. Quattro nuovi errori non bloccano."""
    await registra_utente(client)
    for _ in range(5):
        await _fallisci(client)
    orologio.avanza(minutes=15, seconds=1)

    for _ in range(4):
        await _fallisci(client)

    assert (await accedi(client, EMAIL)).status_code == 200


async def test_blocco_di_un_account_non_tocca_l_altro(client: httpx.AsyncClient) -> None:
    """RNF-SIC-03: il blocco di un account non riguarda un altro account."""
    await registra_utente(client, EMAIL)
    await registra_utente(client, EMAIL_SECONDO)
    for _ in range(5):
        await _fallisci(client, EMAIL)

    assert errore_di(await accedi(client, EMAIL), 403)["codice"] == "ACCOUNT_BLOCCATO"
    assert (await accedi(client, EMAIL_SECONDO)).status_code == 200


async def test_sei_tentativi_concorrenti_bloccano_l_account(client: httpx.AsyncClient) -> None:
    """RNF-SIC-03: sei tentativi errati contemporanei contano tutti. Cinque danno
    CREDENZIALI_ERRATE, il sesto è rifiutato con ACCOUNT_BLOCCATO, e la password giusta non
    entra più.
    """
    await registra_utente(client)

    risposte = await asyncio.gather(*(accedi(client, EMAIL, PASSWORD_SBAGLIATA) for _ in range(6)))

    esiti = sorted((r.status_code, r.json()["errore"]["codice"]) for r in risposte)
    attesi = sorted([(401, "CREDENZIALI_ERRATE")] * 5 + [(403, "ACCOUNT_BLOCCATO")])
    assert esiti == attesi
    assert errore_di(await accedi(client, EMAIL), 403)["codice"] == "ACCOUNT_BLOCCATO"


async def test_account_sospeso_con_password_giusta_risponde_account_sospeso(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-01 e UC-02 2c: con la password giusta un account sospeso è rifiutato con
    403 ACCOUNT_SOSPESO.
    """
    await registra_utente(client)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)

    risposta = await accedi(client, EMAIL, PASSWORD)

    assert errore_di(risposta, 403)["codice"] == "ACCOUNT_SOSPESO"


async def test_account_sospeso_con_password_errata_risponde_come_email_inesistente(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-01 e RNF-USA-06: con la password errata un account sospeso dà lo stesso 401
    CREDENZIALI_ERRATE, byte per byte, di un'email inesistente: la sospensione non si rivela.
    """
    await registra_utente(client)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)

    sospeso = await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    inesistente = await accedi(client, EMAIL_INESISTENTE, PASSWORD_SBAGLIATA)

    assert sospeso.status_code == 401
    assert inesistente.status_code == 401
    assert sospeso.content == inesistente.content
    assert errore_di(sospeso, 401)["codice"] == "CREDENZIALI_ERRATE"


@pytest.mark.parametrize(
    "corpo",
    [
        pytest.param(rb'{"email": "a\u0000b@example.org", "password": "x"}', id="email-con-nul"),
        pytest.param(rb'{"email": "\ud800@example.org", "password": "x"}', id="email-surrogato"),
        pytest.param(rb'{"email": "", "password": "x"}', id="email-vuota"),
        pytest.param(rb'{"email": "utente@example.org", "password": "\ud800"}', id="password"),
        pytest.param(rb'{"email": "utente@example.org", "password": ""}', id="password-vuota"),
    ],
)
async def test_credenziali_con_caratteri_anomali_non_causano_un_errore_interno(
    client: httpx.AsyncClient, corpo: bytes
) -> None:
    """RNF-USA-06: caratteri che JSON ammette ma la base dati no danno un rifiuto leggibile."""
    await registra_utente(client)

    risposta = await client.post(
        "/api/account/accesso", content=corpo, headers={"content-type": "application/json"}
    )

    assert risposta.status_code in (401, 422), risposta.text
    assert risposta.json()["errore"]["messaggio"]
