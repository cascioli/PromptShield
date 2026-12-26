"""Scadenza della sessione: RNF-SIC-02, RF-ACC-02, RF-ADM-01.

La sessione scade dopo 30 minuti senza richieste e comunque 24 ore dopo l'accesso. Senza una
sessione valida l'API risponde 401 NON_AUTENTICATO. Un utente sospeso perde la sessione.
"""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    NOME_COOKIE,
    accedi,
    errore_di,
    imposta_stato,
    registra_utente,
)
from test.supporto.orologio import OrologioFinto

CORRENTE = "/api/account/corrente"
# Letture che la pagina fa da sola: non sono attività dell'utente (RNF-SIC-02)
AUTOMATICA = {"X-Aggiornamento-Automatico": "true"}


async def _accedi_come_utente(client: httpx.AsyncClient) -> None:
    await registra_utente(client)
    risposta = await accedi(client, EMAIL)
    assert risposta.status_code == 200, risposta.text


async def test_sessione_valida_a_29_minuti_e_59_secondi_dall_ultima_richiesta(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: 29 min 59 s senza richieste, la sessione è ancora valida."""
    await _accedi_come_utente(client)

    orologio.avanza(minutes=29, seconds=59)

    assert (await client.get("/api/account/corrente")).status_code == 200


async def test_sessione_scaduta_a_30_minuti_e_1_secondo_senza_richieste(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: 30 min 1 s senza richieste, la sessione è scaduta: 401 NON_AUTENTICATO."""
    await _accedi_come_utente(client)

    orologio.avanza(minutes=30, seconds=1)

    risposta = await client.get("/api/account/corrente")
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_richieste_ogni_20_minuti_rinnovano_ma_il_limite_di_24_ore_resta(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: una richiesta ogni 20 minuti rinnova la sessione, fino a 23 h 40 min dall'accesso
    (71 richieste). A 24 h 1 s dall'accesso la sessione è scaduta comunque, anche se l'ultima
    richiesta è di 20 minuti e 1 secondo prima.
    """
    await _accedi_come_utente(client)

    for _ in range(71):
        orologio.avanza(minutes=20)
        assert (await client.get("/api/account/corrente")).status_code == 200

    orologio.avanza(minutes=20, seconds=1)
    risposta = await client.get("/api/account/corrente")
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_senza_cookie_risponde_401_non_autenticato(client: httpx.AsyncClient) -> None:
    """RF-ACC-02: senza cookie di sessione GET /corrente risponde 401 NON_AUTENTICATO."""
    risposta = await client.get("/api/account/corrente")

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_cookie_inventato_risponde_401_non_autenticato(client: httpx.AsyncClient) -> None:
    """RNF-SIC-02: un cookie di sessione inventato non vale: 401 NON_AUTENTICATO."""
    intestazioni = {"Cookie": f"{NOME_COOKIE}=valore-inventato-da-un-visitatore"}

    risposta = await client.get("/api/account/corrente", headers=intestazioni)

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_cookie_scaduto_resta_non_valido(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: dopo la scadenza il cookie resta non valido, anche chiedendo più tardi."""
    await _accedi_come_utente(client)
    orologio.avanza(minutes=31)
    assert errore_di(await client.get("/api/account/corrente"), 401)["codice"] == "NON_AUTENTICATO"

    orologio.avanza(hours=1)

    assert errore_di(await client.get("/api/account/corrente"), 401)["codice"] == "NON_AUTENTICATO"


async def test_letture_automatiche_non_rinnovano_la_sessione(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: le letture automatiche (intestazione X-Aggiornamento-Automatico: true) non
    sono attività dell'utente. Con una lettura automatica al minuto, dopo l'accesso, la sessione
    vale fino a 29 minuti; a 30 min 1 s dall'accesso è scaduta: 401 NON_AUTENTICATO.
    """
    await _accedi_come_utente(client)

    for _ in range(29):
        orologio.avanza(minutes=1)
        assert (await client.get(CORRENTE, headers=AUTOMATICA)).status_code == 200

    orologio.avanza(minutes=1, seconds=1)
    risposta = await client.get(CORRENTE, headers=AUTOMATICA)
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_richiesta_normale_a_20_minuti_rinnova_anche_con_letture_automatiche(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: una richiesta dell'utente a 20 minuti rinnova la sessione. Le letture
    automatiche che seguono, una al minuto, la tengono valida fino a 49 min 59 s dall'accesso.
    """
    await _accedi_come_utente(client)
    orologio.avanza(minutes=20)
    assert (await client.get(CORRENTE)).status_code == 200

    for _ in range(29):
        orologio.avanza(minutes=1)
        assert (await client.get(CORRENTE, headers=AUTOMATICA)).status_code == 200

    orologio.avanza(seconds=59)
    assert (await client.get(CORRENTE, headers=AUTOMATICA)).status_code == 200


async def test_letture_automatiche_non_prolungano_la_sessione_oltre_30_minuti_dall_ultima_richiesta(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: l'ultima richiesta dell'utente è a 20 minuti. Le letture automatiche fino a
    49 min 59 s non la rinnovano: a 50 min 1 s dall'accesso (30 min 1 s dopo quella richiesta) la
    sessione è scaduta, 401 NON_AUTENTICATO.
    """
    await _accedi_come_utente(client)
    orologio.avanza(minutes=20)
    assert (await client.get(CORRENTE)).status_code == 200
    for _ in range(29):
        orologio.avanza(minutes=1)
        assert (await client.get(CORRENTE, headers=AUTOMATICA)).status_code == 200
    orologio.avanza(seconds=59)
    assert (await client.get(CORRENTE, headers=AUTOMATICA)).status_code == 200

    orologio.avanza(seconds=2)

    risposta = await client.get(CORRENTE, headers=AUTOMATICA)
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_letture_automatiche_senza_cookie_rispondono_401_non_autenticato(
    client: httpx.AsyncClient,
) -> None:
    """RNF-SIC-02: con l'intestazione automatica valgono i controlli normali: senza cookie di
    sessione la risposta è 401 NON_AUTENTICATO.
    """
    risposta = await client.get(CORRENTE, headers=AUTOMATICA)

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_sessione_valida_a_23_h_59_min_e_scaduta_a_24_h_1_s_con_richieste_ogni_20_minuti(
    client: httpx.AsyncClient, orologio: OrologioFinto
) -> None:
    """RNF-SIC-02: con una richiesta ogni 20 minuti la sessione è ancora valida a 23 h 59 min
    dall'accesso e scaduta a 24 h 1 s, anche se l'ultima richiesta è di 1 min 1 s prima.
    """
    await _accedi_come_utente(client)
    for _ in range(71):
        orologio.avanza(minutes=20)
        assert (await client.get(CORRENTE)).status_code == 200

    orologio.avanza(minutes=19)
    assert (await client.get(CORRENTE)).status_code == 200

    orologio.avanza(minutes=1, seconds=1)
    risposta = await client.get(CORRENTE)
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_utente_sospeso_dopo_l_accesso_perde_la_sessione(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-01: se l'amministratore sospende l'utente mentre la sessione è aperta, la sessione
    non funziona più: 401 NON_AUTENTICATO. Il codice 401 è una scelta del contratto #4 (il
    documento non lo fissa per questo caso).
    """
    await _accedi_come_utente(client)
    assert (await client.get("/api/account/corrente")).status_code == 200

    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)

    risposta = await client.get("/api/account/corrente")
    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"
