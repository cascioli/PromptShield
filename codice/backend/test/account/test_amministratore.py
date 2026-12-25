"""Primo amministratore e ruoli: decisione dell'issue #1 (primo amministratore dal file di
configurazione al primo avvio), RF-ADM-01, RNF-SIC-02, RF-ACC-02.

Agli avvii successivi non cambia nulla. Senza valori, o con una password sotto i 12 caratteri,
l'avvio fallisce con un messaggio che non contiene la password.
"""

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.dipendenze import AmministratoreCorrente
from promptshield.configurazione import Configurazione
from test.account.aiuti import (
    PASSWORD_CORTA,
    accedi,
    app_con_client,
    errore_di,
    id_valido,
    numero_amministratori,
)
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE

NUOVA_EMAIL = "altro-amministratore@example.org"
NUOVA_PASSWORD = "altra password lunga"


async def _rotta_riservata(amministratore: AmministratoreCorrente) -> dict[str, str]:
    return {"esito": "ok"}


async def test_primo_amministratore_creato_dalla_configurazione_puo_accedere(
    client: httpx.AsyncClient,
) -> None:
    """Issue #1, decisione 'Primo amministratore': il file di configurazione crea il primo
    amministratore, che accede con ruolo AMMINISTRATORE.
    """
    risposta = await accedi(client, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)

    assert risposta.status_code == 200
    corpo = risposta.json()
    assert set(corpo) == {"id", "email", "ruolo"}
    assert id_valido(corpo["id"])
    assert corpo["email"] == EMAIL_AMMINISTRATORE
    assert corpo["ruolo"] == "AMMINISTRATORE"


async def test_secondo_avvio_con_la_stessa_configurazione_non_crea_altri_amministratori(
    app: FastAPI, configurazione: Configurazione, sessione: AsyncSession
) -> None:
    """Issue #1 e contratto #4: al secondo avvio con la stessa base dati e la stessa
    configurazione non nasce un secondo amministratore.
    """
    assert await numero_amministratori(sessione) == 1

    async with app_con_client(configurazione):
        pass

    assert await numero_amministratori(sessione) == 1


async def test_secondo_avvio_con_altra_configurazione_non_cambia_l_amministratore(
    client: httpx.AsyncClient,
    app: FastAPI,
    configurazione: Configurazione,
    sessione: AsyncSession,
) -> None:
    """Contratto #4: agli avvii successivi non cambia nulla. Con una configurazione che indica
    un altro amministratore e un'altra password, il secondo avvio non crea il nuovo amministratore
    e non cambia la password del primo (RNF-SIC-02).
    """
    cfg = configurazione.model_copy(
        update={"amministratore_email": NUOVA_EMAIL, "amministratore_password": NUOVA_PASSWORD}
    )

    async with app_con_client(cfg) as secondo:
        nuovo = await accedi(secondo, NUOVA_EMAIL, NUOVA_PASSWORD)
        assert errore_di(nuovo, 401)["codice"] == "CREDENZIALI_ERRATE"
        con_nuova_password = await accedi(secondo, EMAIL_AMMINISTRATORE, NUOVA_PASSWORD)
        assert errore_di(con_nuova_password, 401)["codice"] == "CREDENZIALI_ERRATE"

    assert await numero_amministratori(sessione) == 1
    ancora = await accedi(client, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
    assert ancora.status_code == 200
    assert ancora.json()["ruolo"] == "AMMINISTRATORE"


async def test_avvio_senza_email_amministratore_fallisce_nominando_la_variabile(
    configurazione: Configurazione,
) -> None:
    """Contratto #4: senza la email dell'amministratore e senza amministratore nella base dati,
    l'avvio fallisce e il messaggio nomina AMMINISTRATORE_EMAIL. Non nomina la password, che è
    presente.
    """
    cfg = configurazione.model_copy(update={"amministratore_email": ""})

    with pytest.raises(Exception, match="AMMINISTRATORE_EMAIL") as informazioni:
        async with app_con_client(cfg):
            pass

    assert "AMMINISTRATORE_PASSWORD" not in str(informazioni.value)


async def test_avvio_senza_password_amministratore_fallisce_nominando_la_variabile(
    configurazione: Configurazione,
) -> None:
    """Contratto #4: senza la password dell'amministratore e senza amministratore nella base dati,
    l'avvio fallisce e il messaggio nomina AMMINISTRATORE_PASSWORD. Non nomina l'email, che è
    presente.
    """
    cfg = configurazione.model_copy(update={"amministratore_password": ""})

    with pytest.raises(Exception, match="AMMINISTRATORE_PASSWORD") as informazioni:
        async with app_con_client(cfg):
            pass

    assert "AMMINISTRATORE_EMAIL" not in str(informazioni.value)


async def test_con_un_amministratore_esistente_l_avvio_non_richiede_i_valori(
    app: FastAPI, configurazione: Configurazione, sessione: AsyncSession
) -> None:
    """Issue #1: i valori servono solo al primo avvio. Dopo si possono togliere dal file, così la
    password iniziale non resta scritta in chiaro.
    """
    cfg = configurazione.model_copy(
        update={"amministratore_email": None, "amministratore_password": None}
    )

    async with app_con_client(cfg) as client:
        accesso = await accedi(client, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
        assert accesso.status_code == 200

    assert await numero_amministratori(sessione) == 1


async def test_password_amministratore_sotto_12_caratteri_blocca_la_configurazione_o_l_avvio(
    configurazione: Configurazione,
) -> None:
    """RNF-SIC-02: una password di 11 caratteri nella configurazione impedisce la creazione
    dell'amministratore. Il fallimento può avvenire alla costruzione della configurazione o
    all'avvio. Il messaggio nomina la variabile e non contiene la password.
    """
    campi = configurazione.model_dump()
    campi["amministratore_password"] = PASSWORD_CORTA
    assert len(PASSWORD_CORTA) == 11

    with pytest.raises(Exception, match=r"(?i)amministratore_password") as informazioni:
        cfg = Configurazione(_env_file=None, **campi)
        async with app_con_client(cfg):
            pass

    assert PASSWORD_CORTA not in str(informazioni.value)


async def test_rotta_riservata_risponde_403_all_utente_normale_401_senza_sessione_200_all_admin(
    app: FastAPI,
    client: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
) -> None:
    """RF-ADM-01 e contratto #4: AmministratoreCorrente dà 401 NON_AUTENTICATO senza sessione,
    403 a un utente normale e 200 all'amministratore.
    """
    app.add_api_route("/api/prova-amministratore", _rotta_riservata, methods=["GET"])

    senza_sessione = await client.get("/api/prova-amministratore")
    assert errore_di(senza_sessione, 401)["codice"] == "NON_AUTENTICATO"

    da_utente = await utente.get("/api/prova-amministratore")
    assert da_utente.status_code == 403

    da_amministratore = await amministratore.get("/api/prova-amministratore")
    assert da_amministratore.status_code == 200
    assert da_amministratore.json() == {"esito": "ok"}
