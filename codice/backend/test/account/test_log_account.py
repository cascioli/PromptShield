"""Log: RNF-SIC-08. I log non devono contenere password, token, intestazioni dei bersagli né canary.

Il test registra tutti i log al livello DEBUG, su ogni logger, poi percorre registrazione, accesso
sbagliato, accesso giusto, uso della sessione, uscita e un errore di validazione. Nei log non deve
comparire né la password né il valore del cookie di sessione.
"""

import logging

import httpx
import pytest

from test.account.aiuti import (
    EMAIL,
    PASSWORD_CORTA,
    PASSWORD_SBAGLIATA,
    accedi,
    registra,
    valore_cookie,
)
from test.supporto.account import PASSWORD

MARCATORE = "marcatore-di-prova-dei-log"


@pytest.fixture
def log_di_tutti_i_logger(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """Cattura DEBUG sul root e su ogni logger già creato."""
    caplog.set_level(logging.DEBUG)
    for nome in list(logging.root.manager.loggerDict):
        caplog.set_level(logging.DEBUG, logger=nome)
    return caplog


async def test_log_non_contengono_password_ne_valore_del_cookie(
    client: httpx.AsyncClient, log_di_tutti_i_logger: pytest.LogCaptureFixture
) -> None:
    """RNF-SIC-08: nessun log, al livello DEBUG, contiene la password, la password sbagliata, la
    password troppo corta o il valore del cookie di sessione.
    """
    logging.getLogger("promptshield.prova").debug(MARCATORE)
    await registra(client, EMAIL)
    await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    accesso = await accedi(client, EMAIL)
    valore = valore_cookie(accesso)
    assert (await client.get("/api/account/corrente")).status_code == 200
    assert (await client.post("/api/account/uscita")).status_code == 204
    risposta_invalida = await registra(client, "altro@example.org", password=PASSWORD_CORTA)
    assert risposta_invalida.status_code == 422

    testo = log_di_tutti_i_logger.text
    assert MARCATORE in testo, "la cattura dei log non funziona: il test non prova nulla"
    assert PASSWORD not in testo
    assert PASSWORD_SBAGLIATA not in testo
    assert PASSWORD_CORTA not in testo
    assert valore not in testo
