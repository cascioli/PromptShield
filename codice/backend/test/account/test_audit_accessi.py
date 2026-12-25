"""Registro di audit degli accessi: RF-ADM-03, RNF-SIC-08, UC-02 passo 4 e 2b.

Ogni esito di ACCESSO va nel registro: riuscito, password errata, email inesistente (senza autore
e senza l'email tentata), bloccato, sospeso. Anche USCITA. L'istante è quello del tempo simulato
e la password non compare in nessuna colonna di voce_audit. Ogni esito ha dettagli diversi.

Il tempo simulato avanza di un secondo prima di ogni passo, così l'ordine delle voci è certo.
"""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    EMAIL_INESISTENTE,
    EMAIL_SECONDO,
    PASSWORD_SBAGLIATA,
    accedi,
    contenuto_account,
    imposta_stato,
    registra_utente,
    righe,
    valore_cookie,
    voci_audit,
)
from test.supporto.account import PASSWORD
from test.supporto.orologio import OrologioFinto

EMAIL_TERZO = "terzo@example.org"


async def _accessi(sessione: AsyncSession) -> list[dict[str, object]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == "ACCESSO"]


async def test_accesso_riuscito_e_annotato_con_autore_e_istante_del_tempo_simulato(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-03: un accesso riuscito produce una voce ACCESSO con autore l'utente e istante
    uguale al tempo simulato.
    """
    id_utente = await registra_utente(client)
    orologio.avanza(hours=5, minutes=7)

    risposta = await accedi(client, EMAIL)

    assert risposta.status_code == 200
    voci = await _accessi(sessione)
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_utente
    assert voci[0]["istante"] == orologio.adesso()


async def test_password_errata_e_annotata_con_l_utente_come_autore(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e UC-02 2b: una password errata produce una voce ACCESSO con autore l'utente."""
    id_utente = await registra_utente(client)

    risposta = await accedi(client, EMAIL, PASSWORD_SBAGLIATA)

    assert risposta.status_code == 401
    voci = await _accessi(sessione)
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_utente


async def test_email_inesistente_e_annotata_senza_autore_e_senza_email_tentata(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RF-ADM-03: un'email inesistente produce una voce ACCESSO senza autore. L'email tentata non
    compare in nessuna colonna della base dati.
    """
    await registra_utente(client)

    risposta = await accedi(client, EMAIL_INESISTENTE, PASSWORD_SBAGLIATA)

    assert risposta.status_code == 401
    voci = await _accessi(sessione)
    assert len(voci) == 1
    assert voci[0]["autore_id"] is None
    assert EMAIL_INESISTENTE not in await contenuto_account(sessione)


async def test_accesso_bloccato_e_annotato_con_l_utente_e_dettagli_diversi(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e UC-02 2a: cinque errori più il tentativo bloccato danno sei voci ACCESSO, tutte
    con autore l'utente. La voce del blocco ha dettagli diversi da quella di un errore.
    """
    id_utente = await registra_utente(client)
    for _ in range(5):
        orologio.avanza(seconds=1)
        await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    orologio.avanza(seconds=1)

    risposta = await accedi(client, EMAIL)

    assert risposta.status_code == 403
    voci = await _accessi(sessione)
    assert len(voci) == 6
    assert all(str(voce["autore_id"]) == id_utente for voce in voci)
    assert voci[5]["dettagli"] != voci[0]["dettagli"]


async def test_account_sospeso_e_annotato_con_l_utente_e_dettagli_diversi(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-01 e RF-ADM-03: l'accesso riuscito e quello rifiutato perché sospeso sono due voci
    ACCESSO con autore l'utente e dettagli diversi.
    """
    id_utente = await registra_utente(client)
    orologio.avanza(seconds=1)
    assert (await accedi(client, EMAIL)).status_code == 200
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)
    orologio.avanza(seconds=1)

    risposta = await accedi(client, EMAIL)

    assert risposta.status_code == 403
    voci = await _accessi(sessione)
    assert len(voci) == 2
    assert all(str(voce["autore_id"]) == id_utente for voce in voci)
    assert voci[1]["dettagli"] != voci[0]["dettagli"]


async def test_uscita_e_annotata_con_l_utente_e_istante_del_tempo_simulato(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e UC-04: l'uscita produce una voce USCITA con autore l'utente e istante del tempo
    simulato.
    """
    id_utente = await registra_utente(client)
    assert (await accedi(client, EMAIL)).status_code == 200
    orologio.avanza(minutes=42)

    risposta = await client.post("/api/account/uscita")

    assert risposta.status_code == 204
    voci = [voce for voce in await voci_audit(sessione) if voce["azione"] == "USCITA"]
    assert len(voci) == 1
    assert str(voci[0]["autore_id"]) == id_utente
    assert voci[0]["istante"] == orologio.adesso()


async def test_password_e_cookie_non_compaiono_in_nessuna_colonna_di_voce_audit(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RNF-SIC-08 e RF-ADM-03: dopo registrazione, accessi, uscita e un errore, nessuna colonna di
    voce_audit contiene la password, la password sbagliata o il valore del cookie.
    """
    await registra_utente(client)
    orologio.avanza(seconds=1)
    accesso = await accedi(client, EMAIL)
    valore = valore_cookie(accesso)
    orologio.avanza(seconds=1)
    await accedi(client, EMAIL, PASSWORD_SBAGLIATA)
    orologio.avanza(seconds=1)
    await accedi(client, EMAIL_INESISTENTE, PASSWORD_SBAGLIATA)
    orologio.avanza(seconds=1)
    assert (await client.post("/api/account/uscita")).status_code == 204

    righe_audit = [
        str(riga["riga"])
        for riga in await righe(sessione, "SELECT CAST(t AS text) AS riga FROM voce_audit AS t")
    ]
    assert len(righe_audit) == 5
    for riga in righe_audit:
        assert PASSWORD not in riga
        assert PASSWORD_SBAGLIATA not in riga
        assert valore not in riga


async def test_esiti_diversi_hanno_dettagli_diversi(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-03: riuscito, password errata, email inesistente, sospeso e bloccato danno cinque
    dettagli diversi. Sequenza: riuscito, errore, email inesistente, sospeso, cinque errori su un
    secondo account, poi il tentativo bloccato.
    """
    await registra_utente(client, EMAIL)
    await registra_utente(client, EMAIL_SECONDO)
    await registra_utente(client, EMAIL_TERZO)
    await imposta_stato(sessione, EMAIL_TERZO, StatoAccount.SOSPESO)

    passi = [
        (EMAIL, PASSWORD),
        (EMAIL, PASSWORD_SBAGLIATA),
        (EMAIL_INESISTENTE, PASSWORD_SBAGLIATA),
        (EMAIL_TERZO, PASSWORD),
        *[(EMAIL_SECONDO, PASSWORD_SBAGLIATA)] * 5,
        (EMAIL_SECONDO, PASSWORD),
    ]
    for email, password in passi:
        orologio.avanza(seconds=1)
        await accedi(client, email, password)

    voci = await _accessi(sessione)
    assert len(voci) == len(passi)
    assert voci[2]["autore_id"] is None
    esiti_distinti = {str(voci[i]["dettagli"]) for i in (0, 1, 2, 3, 9)}
    assert len(esiti_distinti) == 5
