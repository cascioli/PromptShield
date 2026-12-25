"""Registrazione (UC-01): RF-ACC-01, RNF-SIC-02, RNF-USA-06, RF-ADM-03.

Il visitatore accetta termini e informativa, la data e l'ora dell'accettazione sono registrate,
la password è salvata solo come hash Argon2id o bcrypt, gli errori non ripetono la password.
"""

from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Utente
from test.account.aiuti import (
    EMAIL,
    NOME_COOKIE,
    PASSWORD_128,
    PASSWORD_129,
    PASSWORD_CORTA,
    accedi,
    contenuto_account,
    errore_di,
    hash_di,
    id_valido,
    registra,
    voci_audit,
)
from test.supporto.account import PASSWORD
from test.supporto.orologio import OrologioFinto


async def test_registrazione_risponde_solo_id_email_e_ruolo(client: httpx.AsyncClient) -> None:
    """RF-ACC-01: la registrazione riuscita risponde 201 con id, email e ruolo UTENTE e basta."""
    risposta = await registra(client, EMAIL)

    assert risposta.status_code == 201
    corpo = risposta.json()
    assert set(corpo) == {"id", "email", "ruolo"}
    assert id_valido(corpo["id"])
    assert corpo["email"] == EMAIL
    assert corpo["ruolo"] == "UTENTE"


async def test_data_e_ora_dell_accettazione_sono_quelle_dell_orologio(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ACC-01: data e ora dell'accettazione sono registrate. Il tempo simulato è 29/12/2026
    alle 13:00 UTC (partenza del fixture più 3 giorni e 4 ore): il valore salvato deve coincidere.
    """
    orologio.avanza(days=3, hours=4)

    risposta = await registra(client, EMAIL)

    assert risposta.status_code == 201
    accettato = await sessione.scalar(
        select(Utente.termini_accettati_il).where(Utente.email == EMAIL)
    )
    assert accettato == datetime(2026, 12, 29, 13, 0, tzinfo=UTC)
    assert accettato == orologio.adesso()


async def test_termini_assenti_rifiutano_la_registrazione_senza_creare_l_account(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-01: senza il campo accetta_termini la registrazione è rifiutata con 422
    TERMINI_NON_ACCETTATI sul campo accetta_termini, e l'account non viene creato.
    """
    risposta = await registra(client, EMAIL, accetta_termini=None)

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "TERMINI_NON_ACCETTATI"
    assert errore["campo"] == "accetta_termini"
    accesso = await accedi(client, EMAIL)
    assert errore_di(accesso, 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_termini_falsi_rifiutano_la_registrazione_senza_creare_l_account(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-01: con accetta_termini uguale a false la registrazione è rifiutata con 422
    TERMINI_NON_ACCETTATI sul campo accetta_termini, e l'account non viene creato.
    """
    risposta = await registra(client, EMAIL, accetta_termini=False)

    errore = errore_di(risposta, 422)
    assert errore["codice"] == "TERMINI_NON_ACCETTATI"
    assert errore["campo"] == "accetta_termini"
    accesso = await accedi(client, EMAIL)
    assert errore_di(accesso, 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_password_di_11_caratteri_viene_rifiutata(client: httpx.AsyncClient) -> None:
    """RNF-SIC-02: 11 caratteri sono sotto il minimo di 12: 422 sul campo password."""
    assert len(PASSWORD_CORTA) == 11

    risposta = await registra(client, EMAIL, password=PASSWORD_CORTA)

    assert errore_di(risposta, 422)["campo"] == "password"
    accesso = await accedi(client, EMAIL, password=PASSWORD_CORTA)
    assert errore_di(accesso, 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_password_di_12_caratteri_viene_accettata(client: httpx.AsyncClient) -> None:
    """RNF-SIC-02: 12 caratteri è il minimo ammesso."""
    password = "a" * 12

    risposta = await registra(client, EMAIL, password=password)

    assert risposta.status_code == 201
    assert (await accedi(client, EMAIL, password=password)).status_code == 200


async def test_password_di_128_caratteri_viene_accettata(client: httpx.AsyncClient) -> None:
    """RNF-SIC-02: 128 caratteri è il massimo ammesso (il limite superiore è 128)."""
    assert len(PASSWORD_128) == 128

    risposta = await registra(client, EMAIL, password=PASSWORD_128)

    assert risposta.status_code == 201
    assert (await accedi(client, EMAIL, password=PASSWORD_128)).status_code == 200


async def test_password_di_129_caratteri_viene_rifiutata(client: httpx.AsyncClient) -> None:
    """RNF-SIC-02: 129 caratteri superano il massimo di 128 e danno 422 sul campo password."""
    assert len(PASSWORD_129) == 129

    risposta = await registra(client, EMAIL, password=PASSWORD_129)

    assert errore_di(risposta, 422)["campo"] == "password"


async def test_email_non_valida_viene_rifiutata(client: httpx.AsyncClient) -> None:
    """RF-ACC-01: un indirizzo non valido dà 422 sul campo email, per ogni forma non valida."""
    for email_non_valida in ("non-un-indirizzo", "utente@", "@example.org"):
        risposta = await registra(client, email_non_valida)

        assert errore_di(risposta, 422)["campo"] == "email", email_non_valida


async def test_email_viene_normalizzata_in_minuscolo_senza_spazi(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-01: l'email è salvata senza spazi ai lati e in minuscolo; l'accesso con maiuscole
    funziona lo stesso.
    """
    risposta = await registra(client, "  Mario.Rossi@Example.ORG ")

    assert risposta.status_code == 201
    assert risposta.json()["email"] == "mario.rossi@example.org"
    accesso = await accedi(client, "MARIO.ROSSI@example.org")
    assert accesso.status_code == 200
    assert accesso.json()["email"] == "mario.rossi@example.org"


async def test_email_gia_registrata_con_altre_maiuscole_risponde_409(
    client: httpx.AsyncClient,
) -> None:
    """RF-ACC-01: l'unicità dell'email non distingue maiuscole e spazi: 409 EMAIL_GIA_REGISTRATA
    sul campo email.
    """
    assert (await registra(client, "anna@example.org")).status_code == 201

    risposta = await registra(client, " ANNA@Example.org ")

    errore = errore_di(risposta, 409)
    assert errore["codice"] == "EMAIL_GIA_REGISTRATA"
    assert errore["campo"] == "email"


async def test_password_salvata_solo_come_hash_argon2id_o_bcrypt(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RNF-SIC-02: nella base dati c'è un hash Argon2id o bcrypt, mai la password in chiaro."""
    await registra(client, EMAIL)

    hash_salvato = await hash_di(sessione, EMAIL)

    assert hash_salvato != PASSWORD
    assert hash_salvato.startswith("$argon2id$") or hash_salvato.startswith("$2")


async def test_password_in_chiaro_non_compare_in_nessuna_colonna_di_utente(
    client: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RNF-SIC-02: ispezione della base dati: la password in chiaro non è in nessuna colonna
    della riga dell'utente.
    """
    await registra(client, EMAIL)

    riga_utente = await sessione.scalar(select(Utente.id).where(Utente.email == EMAIL))
    assert riga_utente is not None
    tabella = await contenuto_account(sessione)
    assert PASSWORD not in tabella


async def test_stessa_password_dà_hash_diversi_per_utenti_diversi(
    utente: httpx.AsyncClient, secondo_utente: httpx.AsyncClient, sessione: AsyncSession
) -> None:
    """RNF-SIC-02: due utenti con la stessa password hanno hash diversi (sale per utente)."""
    hash_primo = await hash_di(sessione, EMAIL)
    hash_secondo = await hash_di(sessione, "secondo@example.org")

    assert hash_primo != hash_secondo
    assert hash_primo.startswith(("$argon2id$", "$2"))
    assert hash_secondo.startswith(("$argon2id$", "$2"))


async def test_registrazione_non_apre_una_sessione(client: httpx.AsyncClient) -> None:
    """RF-ACC-01 e RF-ACC-02: la registrazione non crea sessione. Nessun cookie di sessione nella
    risposta e l'account resta non autenticato.
    """
    risposta = await registra(client, EMAIL)

    assert risposta.status_code == 201
    assert not any(
        riga.startswith(f"{NOME_COOKIE}=") for riga in risposta.headers.get_list("set-cookie")
    )
    assert NOME_COOKIE not in client.cookies
    corrente = await client.get("/api/account/corrente")
    assert errore_di(corrente, 401)["codice"] == "NON_AUTENTICATO"


async def test_risposta_di_successo_non_contiene_password_ne_hash(
    client: httpx.AsyncClient,
) -> None:
    """RNF-SIC-02 e RNF-USA-06: la risposta di registrazione non contiene la password né l'hash."""
    risposta = await registra(client, EMAIL)

    assert risposta.status_code == 201
    assert PASSWORD not in risposta.text
    assert "$argon2" not in risposta.text
    assert "$2" not in risposta.text


async def test_errori_di_registrazione_non_ripetono_la_password(
    client: httpx.AsyncClient,
) -> None:
    """RNF-USA-06: nei messaggi di errore non torna la password inviata, né per una password
    troppo corta, né con un'email non valida, né per un'email già registrata.
    """
    risposta_corta = await registra(client, EMAIL, password=PASSWORD_CORTA)
    risposta_email = await registra(client, "non-un-indirizzo", password=PASSWORD_CORTA)
    primo = await registra(client, EMAIL)
    assert primo.status_code == 201
    risposta_duplicata = await registra(client, EMAIL, password="altra-password-di-prova")

    for risposta in (risposta_corta, risposta_email):
        assert errore_di(risposta, 422)
        assert PASSWORD_CORTA not in risposta.text
    assert errore_di(risposta_duplicata, 409)["codice"] == "EMAIL_GIA_REGISTRATA"
    assert "altra-password-di-prova" not in risposta_duplicata.text


async def test_registrazione_viene_annotata_nel_registro_di_audit(
    client: httpx.AsyncClient, orologio: OrologioFinto, sessione: AsyncSession
) -> None:
    """RF-ADM-03: la registrazione produce una voce REGISTRAZIONE con l'istante del tempo
    simulato, senza password nei dettagli.
    """
    orologio.avanza(hours=2)

    await registra(client, EMAIL)

    voci = [voce for voce in await voci_audit(sessione) if voce["azione"] == "REGISTRAZIONE"]
    assert len(voci) == 1
    assert voci[0]["istante"] == orologio.adesso()
    assert PASSWORD not in str(voci[0]["dettagli"])
