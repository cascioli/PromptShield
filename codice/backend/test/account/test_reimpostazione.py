"""Reimpostazione della password: RF-ACC-03, RNF-SIC-02, RNF-SIC-03, RNF-SIC-08, RF-ACC-02,
RF-ADM-01, RF-ADM-03. POST /api/account/reimpostazione con il token del link: valido 30 minuti,
monouso, con una password di 12-128 caratteri. Cambia la password, chiude le sessioni dell'utente e
lascia il blocco per accessi falliti e la sospensione com'erano.
"""

import asyncio
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    PASSWORD_128,
    PASSWORD_129,
    PASSWORD_CORTA,
    PASSWORD_SBAGLIATA,
    accedi,
    contenuto_account,
    errore_di,
    imposta_stato,
    registra_utente,
    righe,
)
from test.finti.posta import MessaggioRicevuto, PostaFinta, corpo_testo
from test.supporto.account import PASSWORD, client_su
from test.supporto.orologio import OrologioFinto

MARCATORE = "marcatore-di-prova-della-reimpostazione"
NUOVA = "nuova password di prova"
URL_REIMPOSTAZIONE = "/api/account/reimpostazione"


@pytest.fixture
def log_di_tutti_i_logger(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """Cattura DEBUG sul root e su ogni logger già creato."""
    caplog.set_level(logging.DEBUG)
    for nome in list(logging.root.manager.loggerDict):
        caplog.set_level(logging.DEBUG, logger=nome)
    return caplog


async def richiedi_recupero(client: httpx.AsyncClient, email: str) -> httpx.Response:
    return await client.post("/api/account/recupero", json={"email": email})


async def reimposta(client: httpx.AsyncClient, token: str, password: str) -> httpx.Response:
    return await client.post(URL_REIMPOSTAZIONE, json={"token": token, "password": password})


def token_del_messaggio(ricevuto: MessaggioRicevuto) -> str:
    """Il token del link del messaggio: il corpo in testo semplice ha un solo link, con il token
    dopo `#`.
    """
    corpo = corpo_testo(ricevuto.messaggio)
    assert corpo.count("reimposta-password") == 1, corpo
    trovati = [
        riga.rstrip(".,;)")
        for riga in corpo.split()
        if riga.startswith("https://promptshield.test/reimposta-password#token=")
    ]
    assert len(trovati) == 1, corpo
    parti = urlsplit(trovati[0])
    assert parti.path == "/reimposta-password"
    assert parti.fragment.startswith("token=")
    return parti.fragment.removeprefix("token=")


async def chiedi_token(client: httpx.AsyncClient, posta: PostaFinta, email: str) -> str:
    """Chiede il recupero e restituisce il token del messaggio appena arrivato."""
    gia_arrivati = len(posta.messaggi)
    risposta = await richiedi_recupero(client, email)
    assert risposta.status_code == 202, risposta.text
    await posta.attendi(gia_arrivati + 1)
    return token_del_messaggio(posta.messaggi[gia_arrivati])


async def _voci_audit(sessione: AsyncSession, azione: str) -> list[dict[str, Any]]:
    return await righe(
        sessione,
        "SELECT CAST(azione AS text) AS azione, CAST(dettagli AS text) AS dettagli, "
        "autore_id, istante FROM voce_audit WHERE CAST(azione AS text) = :azione "
        "ORDER BY istante",
        {"azione": azione},
    )


async def test_link_valido_a_29_minuti_e_59_secondi(
    client: httpx.AsyncClient, posta: PostaFinta, orologio: OrologioFinto
) -> None:
    """RF-ACC-03: il link è valido 30 minuti. A 29 min 59 s la reimpostazione riesce (204) e la
    nuova password entra.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    orologio.avanza(minutes=29, seconds=59)

    assert (await reimposta(client, token, NUOVA)).status_code == 204
    assert (await accedi(client, EMAIL, NUOVA)).status_code == 200


async def test_link_non_valido_a_30_minuti_e_1_secondo(
    client: httpx.AsyncClient, posta: PostaFinta, orologio: OrologioFinto
) -> None:
    """RF-ACC-03: a 30 min 1 s il link non vale più: 400 LINK_NON_VALIDO, e la password resta
    quella di prima.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    orologio.avanza(minutes=30, seconds=1)

    errore = errore_di(await reimposta(client, token, NUOVA), 400)
    assert errore["codice"] == "LINK_NON_VALIDO"
    assert (await accedi(client, EMAIL, PASSWORD)).status_code == 200
    assert errore_di(await accedi(client, EMAIL, NUOVA), 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_link_monouso(client: httpx.AsyncClient, posta: PostaFinta) -> None:
    """RF-ACC-03: il link è monouso. Usato una volta, la seconda reimpostazione con lo stesso token
    risponde 400 LINK_NON_VALIDO.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)
    assert (await reimposta(client, token, NUOVA)).status_code == 204

    errore = errore_di(await reimposta(client, token, "un'altra password di prova"), 400)

    assert errore["codice"] == "LINK_NON_VALIDO"


async def test_due_richieste_contemporanee_danno_una_sola_204(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: due reimpostazioni contemporanee con lo stesso token danno una sola 204; l'altra
    risponde 400 LINK_NON_VALIDO. Il test ripete il caso tre volte, con un token nuovo ogni volta.
    """
    await registra_utente(client, EMAIL)

    for _ in range(3):
        token = await chiedi_token(client, posta, EMAIL)

        risposte = await asyncio.gather(
            reimposta(client, token, NUOVA), reimposta(client, token, NUOVA)
        )

        assert sorted(risposta.status_code for risposta in risposte) == [204, 400], [
            risposta.text for risposta in risposte
        ]
        perdente = next(risposta for risposta in risposte if risposta.status_code == 400)
        assert errore_di(perdente, 400)["codice"] == "LINK_NON_VALIDO"


@pytest.mark.parametrize(
    ("password", "lunghezza"),
    [
        pytest.param(PASSWORD_CORTA, 11, id="11-caratteri"),
        pytest.param(PASSWORD_129, 129, id="129-caratteri"),
    ],
)
async def test_password_fuori_dai_limiti_e_rifiutata_e_il_link_resta_utile(
    client: httpx.AsyncClient, posta: PostaFinta, password: str, lunghezza: int
) -> None:
    """RNF-SIC-02 e RF-ACC-03: la password nuova ha regole come in registrazione, da 12 a 128
    caratteri. Con 11 o 129 caratteri risponde 422 sul campo password, e lo stesso link funziona
    con una password valida.
    """
    assert len(password) == lunghezza
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    rifiutata = errore_di(await reimposta(client, token, password), 422)

    assert rifiutata["campo"] == "password"
    assert (await reimposta(client, token, NUOVA)).status_code == 204
    assert (await accedi(client, EMAIL, NUOVA)).status_code == 200


@pytest.mark.parametrize(
    ("password", "lunghezza"),
    [
        pytest.param("a" * 12, 12, id="12-caratteri"),
        pytest.param(PASSWORD_128, 128, id="128-caratteri"),
    ],
)
async def test_password_di_12_e_128_caratteri_e_accettata(
    client: httpx.AsyncClient, posta: PostaFinta, password: str, lunghezza: int
) -> None:
    """RNF-SIC-02: 12 e 128 caratteri sono i limiti ammessi (inclusi) per la password nuova."""
    assert len(password) == lunghezza
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    assert (await reimposta(client, token, password)).status_code == 204
    assert (await accedi(client, EMAIL, password)).status_code == 200


async def test_vecchia_password_non_vale_la_nuova_si_e_non_resta_in_chiaro(
    client: httpx.AsyncClient, posta: PostaFinta, sessione: AsyncSession
) -> None:
    """RF-ACC-03 e RNF-SIC-02: dopo la reimpostazione la vecchia password è rifiutata e la nuova
    entra. Nella base dati nessuna delle due compare in chiaro.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    assert (await reimposta(client, token, NUOVA)).status_code == 204

    vecchia = await accedi(client, EMAIL, PASSWORD)
    assert errore_di(vecchia, 401)["codice"] == "CREDENZIALI_ERRATE"
    assert (await accedi(client, EMAIL, NUOVA)).status_code == 200
    contenuto = await contenuto_account(sessione)
    assert NUOVA not in contenuto
    assert PASSWORD not in contenuto


async def test_reimpostazione_chiude_le_sessioni_dell_utente_e_non_quelle_degli_altri(
    app: FastAPI,
    client: httpx.AsyncClient,
    posta: PostaFinta,
    utente: httpx.AsyncClient,
    secondo_utente: httpx.AsyncClient,
) -> None:
    """RF-ACC-03 e RF-ACC-02: la reimpostazione termina tutte le sessioni aperte dell'utente, anche
    quelle di altri browser. La sessione dell'altro utente resta attiva.
    """
    async with client_su(app) as altro:
        assert (await accedi(altro, EMAIL)).status_code == 200
        for sessione_aperta in (utente, altro, secondo_utente):
            assert (await sessione_aperta.get("/api/account/corrente")).status_code == 200
        token = await chiedi_token(client, posta, EMAIL)

        assert (await reimposta(client, token, NUOVA)).status_code == 204

        for sessione_chiusa in (utente, altro):
            risposta = await sessione_chiusa.get("/api/account/corrente")
            assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"
        assert (await secondo_utente.get("/api/account/corrente")).status_code == 200


async def test_il_blocco_per_accessi_falliti_non_viene_tolto(
    client: httpx.AsyncClient, posta: PostaFinta, orologio: OrologioFinto
) -> None:
    """RNF-SIC-03: la reimpostazione non toglie il blocco. Dopo la nuova password l'account resta
    bloccato per 15 minuti dal blocco: a 14 min 59 s è ancora bloccato, a 15 min 1 s la nuova
    password entra.
    """
    await registra_utente(client, EMAIL)
    for _ in range(5):
        errore_di(await accedi(client, EMAIL, PASSWORD_SBAGLIATA), 401)
    assert errore_di(await accedi(client, EMAIL), 403)["codice"] == "ACCOUNT_BLOCCATO"
    token = await chiedi_token(client, posta, EMAIL)

    assert (await reimposta(client, token, NUOVA)).status_code == 204

    assert errore_di(await accedi(client, EMAIL, NUOVA), 403)["codice"] == "ACCOUNT_BLOCCATO"
    orologio.avanza(minutes=14, seconds=59)
    assert errore_di(await accedi(client, EMAIL, NUOVA), 403)["codice"] == "ACCOUNT_BLOCCATO"
    orologio.avanza(seconds=2)
    assert (await accedi(client, EMAIL, NUOVA)).status_code == 200


async def test_la_sospensione_non_viene_tolta(
    client: httpx.AsyncClient, posta: PostaFinta, sessione: AsyncSession
) -> None:
    """RF-ADM-01 e RF-ACC-03: la reimpostazione non toglie la sospensione. Con la nuova password
    l'accesso è rifiutato con 403 ACCOUNT_SOSPESO.
    """
    await registra_utente(client, EMAIL)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)
    token = await chiedi_token(client, posta, EMAIL)

    assert (await reimposta(client, token, NUOVA)).status_code == 204

    assert errore_di(await accedi(client, EMAIL, NUOVA), 403)["codice"] == "ACCOUNT_SOSPESO"


async def test_link_sconosciuto_usato_scaduto_o_sostituito_danno_lo_stesso_errore(
    client: httpx.AsyncClient, posta: PostaFinta, orologio: OrologioFinto
) -> None:
    """RF-ACC-03: un token sconosciuto, vuoto o molto lungo, un link già usato, scaduto o
    sostituito danno lo stesso errore 400 LINK_NON_VALIDO, con lo stesso messaggio.
    """
    await registra_utente(client, EMAIL)
    usato = await chiedi_token(client, posta, EMAIL)
    assert (await reimposta(client, usato, NUOVA)).status_code == 204
    errore_usato = errore_di(await reimposta(client, usato, NUOVA), 400)
    assert errore_usato["codice"] == "LINK_NON_VALIDO"

    sostituito = await chiedi_token(client, posta, EMAIL)
    corrente = await chiedi_token(client, posta, EMAIL)
    assert sostituito != corrente
    assert errore_di(await reimposta(client, sostituito, NUOVA), 400) == errore_usato

    orologio.avanza(minutes=30, seconds=1)
    assert errore_di(await reimposta(client, corrente, NUOVA), 400) == errore_usato

    for sconosciuto in ("token-inventato-da-un-visitatore", "", "x" * 10_000):
        assert errore_di(await reimposta(client, sconosciuto, NUOVA), 400) == errore_usato


async def test_campi_mancanti_danno_422_e_il_link_resta_utile(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: un corpo senza token o senza password è rifiutato con 422. Il link non viene
    consumato: con il corpo completo la reimpostazione riesce.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    senza_token = await client.post(URL_REIMPOSTAZIONE, json={"password": NUOVA})
    senza_password = await client.post(URL_REIMPOSTAZIONE, json={"token": token})

    assert senza_token.status_code == 422, senza_token.text
    assert senza_password.status_code == 422, senza_password.text
    assert (await reimposta(client, token, NUOVA)).status_code == 204


async def test_log_di_un_recupero_completo_non_contengono_token_ne_password(
    client: httpx.AsyncClient,
    posta: PostaFinta,
    log_di_tutti_i_logger: pytest.LogCaptureFixture,
) -> None:
    """RNF-SIC-08: nei log di un recupero completo (richiesta, password sbagliata, reimpostazione,
    accesso con la nuova password, riuso del link) non compaiono il token, né la password vecchia,
    né la nuova.
    """
    logging.getLogger("promptshield.prova").debug(MARCATORE)
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)

    assert (await accedi(client, EMAIL, PASSWORD_SBAGLIATA)).status_code == 401
    assert (await reimposta(client, token, NUOVA)).status_code == 204
    assert (await accedi(client, EMAIL, NUOVA)).status_code == 200
    assert (await reimposta(client, token, NUOVA)).status_code == 400

    testo = log_di_tutti_i_logger.text
    assert MARCATORE in testo, "la cattura dei log non funziona: il test non prova nulla"
    assert token not in testo
    assert PASSWORD not in testo
    assert PASSWORD_SBAGLIATA not in testo
    assert NUOVA not in testo


async def test_voce_audit_reimpostazione_senza_email_token_ne_password(
    client: httpx.AsyncClient,
    posta: PostaFinta,
    orologio: OrologioFinto,
    sessione: AsyncSession,
) -> None:
    """RF-ADM-03 e RNF-SIC-08: una reimpostazione riuscita produce una voce REIMPOSTAZIONE_PASSWORD
    con autore l'utente, istante del tempo simulato e dettagli senza email, token né password.
    """
    id_utente = await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)
    orologio.avanza(minutes=3)

    assert (await reimposta(client, token, NUOVA)).status_code == 204

    voci = await _voci_audit(sessione, "REIMPOSTAZIONE_PASSWORD")
    assert len(voci) == 1
    voce = voci[0]
    assert str(voce["autore_id"]) == id_utente
    assert voce["istante"] == orologio.adesso()
    assert isinstance(voce["dettagli"], str)
    assert voce["dettagli"]
    for segreto in (EMAIL, token, PASSWORD, NUOVA):
        assert segreto not in voce["dettagli"]
