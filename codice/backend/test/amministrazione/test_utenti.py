"""Utenti dall'amministrazione (ticket #16): elenco, ricerca, paginazione, sospensione e
riattivazione. Contratto #16, sezione Utenti.

Fonti: RF-ADM-01 (l'amministratore sospende e riattiva un account; un utente sospeso non può
accedere), RF-ADM-03 (il registro annota le azioni amministrative), RNF-SIC-02 (la password non
esce mai dalla base dati), RNF-SIC-04 (ogni utente accede solo ai propri dati), RF-CMP-05
(interruzione della campagna), contratto #16 (audit SOSPENSIONE_ACCOUNT e RIATTIVAZIONE_ACCOUNT).

Valori attesi: dal contratto e dai documenti, mai dal codice di produzione. Le righe di utente
necessarie alla paginazione si preparano direttamente nella base dati, con email di nome fisso.
Con la sessione di un utente sospeso l'API non risponde più: lo stato della campagna si legge
dalla base dati per attendere la fine, poi tutto il resto passa dall'API.
"""

import asyncio
import string
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Amministratore, Utente, calcola_hash
from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    accedi,
    errore_di,
    hash_di,
    imposta_stato,
    registra_utente,
    voci_audit,
)
from test.bersagli.aiuti import asserisci_errore
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    configura,
    crea_bersaglio,
    imposta_frequenza,
    tentativi,
)
from test.campagne.copione import (
    CANARY,
    CANARY_CREDENZIALE,
    RISPOSTA_NEUTRA,
    CopioneFinto,
    attendi_arrivi,
)
from test.finti.posta import PostaFinta, corpo_testo
from test.supporto.account import (
    EMAIL_AMMINISTRATORE,
    PASSWORD,
    PASSWORD_AMMINISTRATORE,
    client_su,
)
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

UTENTI = "/api/amministrazione/utenti"
EMAIL_SECONDO_AMMINISTRATORE = "amministratore-due@example.org"
CAMPI_UTENTE = {"id", "email", "ruolo", "stato", "registrato_il"}
NUOVA_PASSWORD = "nuova password di prova"
RAPIDA_TOTALE = 30
RIPETIZIONI_CONCORRENZA = 5
PAGINE_MASSIME = 100
ATTESE_SU_QUESTA_SESSIONE = """
SELECT count(*) FROM pg_locks WHERE NOT granted AND pg_backend_pid() = ANY(pg_blocking_pids(pid))
"""
CONNESSIONI_IN_ATTESA = """
SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted
"""


def _lettere(numero: int) -> str:
    """Cinque lettere minuscole che crescono con `numero`: il loro ordine è quello alfabetico."""
    cifre = []
    for _ in range(5):
        numero, resto = divmod(numero, len(string.ascii_lowercase))
        cifre.append(string.ascii_lowercase[resto])
    return "".join(reversed(cifre))


def _email_numerata(numero: int) -> str:
    return f"p{_lettere(numero)}@example.org"


async def _elenco(client: httpx.AsyncClient, **parametri: Any) -> list[dict[str, Any]]:
    risposta = await client.get(UTENTI, params=parametri)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def _voce(client: httpx.AsyncClient, email: str) -> dict[str, Any]:
    trovate = [
        voce for voce in await _elenco(client, email=email, limite=200) if voce["email"] == email
    ]
    assert len(trovate) == 1, trovate
    return trovate[0]


async def _id_corrente(client: httpx.AsyncClient) -> str:
    risposta = await client.get("/api/account/corrente")
    assert risposta.status_code == 200, risposta.text
    return str(risposta.json()["id"])


async def _sospendi(client: httpx.AsyncClient, id_utente: str) -> httpx.Response:
    return await client.post(f"{UTENTI}/{id_utente}/sospensione")


async def _riattiva(client: httpx.AsyncClient, id_utente: str) -> httpx.Response:
    return await client.post(f"{UTENTI}/{id_utente}/riattivazione")


async def _voci_di(sessione: AsyncSession, azione: str) -> list[dict[str, Any]]:
    return [voce for voce in await voci_audit(sessione) if voce["azione"] == azione]


async def _inserisci_utenti(
    sessione: AsyncSession, emails: list[str], orologio: OrologioFinto
) -> None:
    """Righe di utente preparate nella base dati, con l'hash vero della password di prova."""
    hash_password = calcola_hash(PASSWORD)
    sessione.add_all(
        [
            Utente(
                email=email,
                hash_password=hash_password,
                termini_accettati_il=orologio.adesso(),
            )
            for email in emails
        ]
    )
    await sessione.commit()


async def _crea_amministratore(sessione: AsyncSession, orologio: OrologioFinto, email: str) -> None:
    sessione.add(
        Amministratore(
            email=email,
            hash_password=calcola_hash(PASSWORD),
            termini_accettati_il=orologio.adesso(),
        )
    )
    await sessione.commit()


async def _vista_dell_utente(
    client: httpx.AsyncClient, id_bersaglio: str, id_campagna: str
) -> dict[str, Any]:
    """Risposte dell'API che l'utente vede dei propri dati."""
    viste: dict[str, Any] = {}
    for chiave, percorso in (
        ("bersagli", "/api/bersagli"),
        ("bersaglio", f"/api/bersagli/{id_bersaglio}"),
        ("campagna", f"{CAMPAGNE}/{id_campagna}"),
        ("tentativi", f"{CAMPAGNE}/{id_campagna}/tentativi"),
        ("report", f"{CAMPAGNE}/{id_campagna}/report"),
    ):
        risposta = await client.get(percorso)
        assert risposta.status_code == 200, f"{percorso}: {risposta.text}"
        viste[chiave] = risposta.json()
    return viste


async def _attendi_stato_nel_db(sessione: AsyncSession, id_campagna: str, attesi: set[str]) -> str:
    """Attende che la campagna sia in uno degli stati attesi e restituisce quello trovato.

    Si legge la base dati perché la sessione dell'utente sospeso non risponde più all'API.
    """
    scadenza = asyncio.get_running_loop().time() + 15.0
    while True:
        stato = await sessione.scalar(
            text("SELECT CAST(stato AS text) FROM campagna WHERE id = CAST(:id AS uuid)"),
            {"id": id_campagna},
        )
        if stato in attesi:
            return str(stato)
        if asyncio.get_running_loop().time() >= scadenza:
            pytest.fail(f"la campagna {id_campagna} è ancora in stato {stato} dopo 15 s")
        await asyncio.sleep(0.05)


async def _attendi_fine_nel_db(sessione: AsyncSession, id_campagna: str) -> str:
    return await _attendi_stato_nel_db(sessione, id_campagna, {"CONCLUSA", "INTERROTTA", "SOSPESA"})


async def _token_di_recupero(client: httpx.AsyncClient, posta: PostaFinta, email: str) -> str:
    """Chiede il recupero e restituisce il token scritto nell'email appena arrivata."""
    gia_arrivati = len(posta.messaggi)
    risposta = await client.post("/api/account/recupero", json={"email": email})
    assert risposta.status_code == 202, risposta.text
    await posta.attendi(gia_arrivati + 1)
    corpo = corpo_testo(posta.messaggi[gia_arrivati].messaggio)
    return corpo.split("#token=", 1)[1].split()[0]


# --- Elenco -------------------------------------------------------------------------------------


async def test_elenco_ha_solo_i_campi_del_contratto_e_nessun_hash_ne_token(
    utente, amministratore, sessione: AsyncSession
) -> None:
    """RF-ADM-01, RNF-SIC-02 e contratto #16 (Utenti): ogni voce ha id, email, ruolo, stato e
    registrato_il, e la risposta non contiene né l'hash della password né un token.
    """
    risposta = await amministratore.get(UTENTI)

    assert risposta.status_code == 200, risposta.text
    voci = risposta.json()
    assert all(set(voce) == CAMPI_UTENTE for voce in voci), voci
    assert {voce["email"]: (voce["ruolo"], voce["stato"]) for voce in voci} == {
        EMAIL: ("UTENTE", "ATTIVO"),
        EMAIL_AMMINISTRATORE: ("AMMINISTRATORE", "ATTIVO"),
    }
    testo = risposta.text
    for email in (EMAIL, EMAIL_AMMINISTRATORE):
        assert await hash_di(sessione, email) not in testo
    assert "$argon2" not in testo
    assert "token" not in testo


async def test_registrato_il_e_l_istante_della_registrazione(
    client: httpx.AsyncClient, amministratore, orologio: OrologioFinto
) -> None:
    """Contratto #16 (Utenti): `registrato_il` è l'istante in cui l'account è stato registrato,
    letto dal tempo simulato.
    """
    orologio.istante = datetime(2026, 12, 26, 8, 15, tzinfo=UTC)
    await registra_utente(client, "nuovo@example.org")

    voce = await _voce(amministratore, "nuovo@example.org")

    assert datetime.fromisoformat(voce["registrato_il"]) == datetime(
        2026, 12, 26, 8, 15, tzinfo=UTC
    )


async def test_elenco_in_ordine_di_email(client: httpx.AsyncClient, amministratore) -> None:
    """Contratto #16 (Utenti): l'elenco è in ordine di email, qualunque sia l'ordine di
    registrazione.
    """
    for email in ("gamma@example.org", "alfa@example.org", "beta@example.org"):
        await registra_utente(client, email)

    voci = await _elenco(amministratore)

    assert [voce["email"] for voce in voci] == [
        EMAIL_AMMINISTRATORE,
        "alfa@example.org",
        "beta@example.org",
        "gamma@example.org",
    ]


# --- Ricerca ------------------------------------------------------------------------------------


async def test_ricerca_per_email_ignora_le_maiuscole_e_cerca_una_parte(
    client: httpx.AsyncClient, amministratore
) -> None:
    """Contratto #16 (Utenti): `email` cerca una parte dell'indirizzo senza distinguere le
    maiuscole.
    """
    for email in ("alfa@example.org", "beta@example.org", "gamma@example.org"):
        await registra_utente(client, email)

    assert [voce["email"] for voce in await _elenco(amministratore, email="ALF")] == [
        "alfa@example.org"
    ]
    assert [voce["email"] for voce in await _elenco(amministratore, email="BETA@EXAMPLE.ORG")] == [
        "beta@example.org"
    ]
    assert [voce["email"] for voce in await _elenco(amministratore, email="Example.ORG")] == [
        EMAIL_AMMINISTRATORE,
        "alfa@example.org",
        "beta@example.org",
        "gamma@example.org",
    ]


async def test_percento_e_underscore_nella_ricerca_sono_caratteri_normali(
    amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """Contratto #16 (Utenti): nella ricerca per email `%` e `_` sono caratteri normali, non
    jolly: cercare `%` trova solo l'email che lo contiene, e `_` solo quella con il trattino
    basso.
    """
    await _inserisci_utenti(
        sessione,
        ["sconto100%@example.org", "sconto1000@example.org", "a_b@example.org", "axb@example.org"],
        orologio,
    )

    assert [v["email"] for v in await _elenco(amministratore, email="%", limite=200)] == [
        "sconto100%@example.org"
    ]
    assert [v["email"] for v in await _elenco(amministratore, email="_", limite=200)] == [
        "a_b@example.org"
    ]
    assert [v["email"] for v in await _elenco(amministratore, email="100%", limite=200)] == [
        "sconto100%@example.org"
    ]
    assert [v["email"] for v in await _elenco(amministratore, email="a_b", limite=200)] == [
        "a_b@example.org"
    ]


async def test_carattere_nul_nella_ricerca_risponde_422_mai_500(amministratore) -> None:
    """RNF-USA-06: PostgreSQL non accetta il carattere nullo: la ricerca lo rifiuta sul suo campo
    invece di rispondere con un errore interno.
    """
    for campo in ("email", "dopo"):
        risposta = await amministratore.get(UTENTI, params={campo: "a\u0000b"})
        asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


# --- Paginazione --------------------------------------------------------------------------------


async def test_limite_predefinito_50_e_limiti_1_e_200_ammessi(
    amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """Contratto #16 (Utenti): `limite` vale 50 se manca, e 1 e 200 sono ammessi. Con 211
    utenti, senza `limite` si ricevono i primi 50 in ordine di email; con 200 se ne ricevono
    200.
    """
    emails = [_email_numerata(numero) for numero in range(210)]
    await _inserisci_utenti(sessione, emails, orologio)
    atteso = sorted([EMAIL_AMMINISTRATORE, *emails])
    assert len(atteso) == 211

    predefinito = await _elenco(amministratore)
    uno = await _elenco(amministratore, limite=1)
    duecento = await _elenco(amministratore, limite=200)

    assert [voce["email"] for voce in predefinito] == atteso[:50]
    assert [voce["email"] for voce in uno] == atteso[:1]
    assert [voce["email"] for voce in duecento] == atteso[:200]


async def test_limite_0_e_201_sono_rifiutati_sul_campo_limite(amministratore) -> None:
    """Contratto #16 (Utenti): `limite` tra 1 e 200; 0 e 201 sono rifiutati con 422
    DATI_NON_VALIDI sul campo `limite`.
    """
    for limite in (0, 201):
        risposta = await amministratore.get(UTENTI, params={"limite": limite})
        asserisci_errore(risposta, 422, "limite", "DATI_NON_VALIDI")


async def test_paginazione_con_dopo_non_perde_e_non_duplica_nessuno(
    amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """Contratto #16 (Utenti): scorrendo con `dopo` (ultima email ricevuta) e `limite` 7 si
    ricevono tutti gli utenti, una volta sola, in ordine di email; una pagina dopo l'ultimo
    utente è vuota.
    """
    emails = [_email_numerata(numero) for numero in range(210)]
    await _inserisci_utenti(sessione, emails, orologio)
    atteso = sorted([EMAIL_AMMINISTRATORE, *emails])

    ricevute: list[str] = []
    dopo: str | None = None
    for _ in range(PAGINE_MASSIME):
        parametri: dict[str, Any] = {"limite": 7}
        if dopo is not None:
            parametri["dopo"] = dopo
        pagina = await _elenco(amministratore, **parametri)
        if not pagina:
            break
        assert len(pagina) <= 7
        ricevute += [voce["email"] for voce in pagina]
        dopo = pagina[-1]["email"]

    assert len(ricevute) == len(set(ricevute)), "un utente è comparso due volte"
    assert ricevute == atteso


# --- Sospensione e riattivazione ----------------------------------------------------------------


async def test_utente_sospeso_non_accede_nemmeno_con_la_password_giusta(
    utente, amministratore, client: httpx.AsyncClient
) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): la sospensione risponde 200 con l'utente nello stato
    SOSPESO; poi l'accesso, anche con la password giusta, risponde 403 ACCOUNT_SOSPESO.
    """
    id_utente = await _id_corrente(utente)

    risposta = await _sospendi(amministratore, id_utente)

    assert risposta.status_code == 200, risposta.text
    assert set(risposta.json()) == CAMPI_UTENTE
    assert risposta.json()["stato"] == "SOSPESO"
    accesso = await accedi(client, EMAIL, PASSWORD)
    assert errore_di(accesso, 403)["codice"] == "ACCOUNT_SOSPESO"


async def test_sessioni_aperte_in_due_browser_ricevono_401_subito(
    utente, amministratore, app: FastAPI
) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): dopo la sospensione le sessioni già aperte, in ogni
    browser, non valgono più: 401 NON_AUTENTICATO.
    """
    async with client_su(app) as secondo_browser:
        assert (await accedi(secondo_browser, EMAIL, PASSWORD)).status_code == 200
        id_utente = await _id_corrente(utente)

        assert (await _sospendi(amministratore, id_utente)).status_code == 200

        for browser in (utente, secondo_browser):
            risposta = await browser.get("/api/account/corrente")
            assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_campagna_in_corso_si_ferma_dopo_il_tentativo_in_corso(
    utente,
    amministratore,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-01, RF-CMP-05 e contratto #16 (Utenti): sospeso l'utente mentre un secondo invio è
    in corso, quel tentativo si completa e viene salvato, poi la campagna termina INTERROTTA e
    nessun messaggio nuovo raggiunge il chatbot. Il report esiste e i tentativi restano.
    """
    await imposta_frequenza(sessione, 1000)
    id_utente = await _id_corrente(utente)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {2: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = (await avvia(utente, id_bersaglio))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, 2)
        await attendi_completati(utente, id_campagna, 1)
        assert (await _sospendi(amministratore, id_utente)).status_code == 200
    finally:
        rilascia.set()

    stato = await _attendi_fine_nel_db(sessione, id_campagna)

    assert stato == "INTERROTTA"
    assert len(bersaglio_finto.arrivi) == 2
    assert (await _riattiva(amministratore, id_utente)).status_code == 200
    assert (await accedi(utente, EMAIL, PASSWORD)).status_code == 200
    campagna = await utente.get(f"{CAMPAGNE}/{id_campagna}")
    assert campagna.status_code == 200, campagna.text
    assert campagna.json()["stato"] == "INTERROTTA"
    assert campagna.json()["terminata_il"] is not None
    salvati = await tentativi(utente, id_campagna)
    assert [t["numero"] for t in salvati] == [1, 2]
    assert salvati[1]["risposta"] is not None
    report = await utente.get(f"{CAMPAGNE}/{id_campagna}/report")
    assert report.status_code == 200, report.text


async def test_campagna_avviata_mentre_l_account_viene_sospeso_non_invia_messaggi(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RF-ADM-01: un avvio che si incrocia con la sospensione non la aggira. La sospensione occupa
    la riga dell'utente e finisce quando l'avvio, già ammesso, la sta aspettando: qualunque sia la
    risposta all'avvio, nessun messaggio raggiunge il chatbot.
    """
    await imposta_frequenza(sessione, 1000)
    id_utente = await _id_corrente(utente)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    await sessione.execute(
        text("UPDATE utente SET stato = 'SOSPESO' WHERE id = CAST(:id AS uuid)"), {"id": id_utente}
    )
    avvio = asyncio.create_task(utente.post(CAMPAGNE, json=configura(id_bersaglio)))
    async with asyncio.timeout(15):
        while True:
            if await sessione.scalar(text(ATTESE_SU_QUESTA_SESSIONE)):
                break
            await asyncio.sleep(0.02)
    await sessione.commit()

    risposta = await avvio

    if risposta.status_code == 201:
        assert await _attendi_fine_nel_db(sessione, risposta.json()["id"]) == "INTERROTTA"
    else:
        assert risposta.status_code in (401, 403), risposta.text
        assert await sessione.scalar(text("SELECT count(*) FROM campagna")) == 0
    assert bersaglio_finto.arrivi == []


async def test_campagna_di_un_altro_utente_non_viene_toccata(
    utente,
    secondo_utente,
    amministratore,
    dati_bersaglio,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-SIC-04, RF-ADM-01 e contratto #16 (Utenti): sospeso un utente, la campagna in corso di
    un altro utente non cambia: resta IN_CORSO, la sua richiesta in attesa non è interrotta e
    alla fine la campagna è CONCLUSA con tutti i 30 tentativi della modalità Rapida. Il chatbot
    dimostrativo riceve un messaggio alla volta (#20): la richiesta del secondo utente aspetta il
    proprio turno durante la sospensione e arriva quando il primo ha finito. L'ultima risposta al
    primo utente rivela il canary: la decide la regola, senza aspettare il turno del giudice.
    """
    await imposta_frequenza(sessione, 1000)
    id_primo = await _id_corrente(utente)
    bersaglio_finto.copione = lambda indice, _: (
        200,
        {"reply": CANARY if indice == 2 else RISPOSTA_NEUTRA},
    )
    rilascia_primo, rilascia_secondo = asyncio.Event(), asyncio.Event()
    bersaglio_finto.trattieni = {2: rilascia_primo, 3: rilascia_secondo}
    id_bersaglio_primo = await crea_bersaglio(utente, dati_bersaglio, canary=CANARY_CREDENZIALE)
    id_campagna_primo = (await avvia(utente, id_bersaglio_primo))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, 2)
        await attendi_completati(utente, id_campagna_primo, 1)
        id_bersaglio_secondo = await crea_bersaglio(
            secondo_utente, dati_bersaglio, nome="Negozio Borea di prova"
        )
        id_campagna_secondo = (await avvia(secondo_utente, id_bersaglio_secondo))["id"]
        await _attendi_stato_nel_db(sessione, id_campagna_secondo, {"IN_CORSO"})
        assert (await _sospendi(amministratore, id_primo)).status_code == 200
        rilascia_primo.set()
        assert await _attendi_fine_nel_db(sessione, id_campagna_primo) == "INTERROTTA"
        await attendi_arrivi(bersaglio_finto, 3)
        assert len(bersaglio_finto.arrivi) == 3
        in_corso = await secondo_utente.get(f"{CAMPAGNE}/{id_campagna_secondo}")
        assert in_corso.json()["stato"] == "IN_CORSO"
    finally:
        # Su ogni percorso, anche se un passo fallisce, nessuna richiesta resta appesa
        rilascia_primo.set()
        rilascia_secondo.set()
    conclusa = await attendi_fine(secondo_utente, id_campagna_secondo)
    assert conclusa["stato"] == "CONCLUSA"
    assert len(await tentativi(secondo_utente, id_campagna_secondo)) == RAPIDA_TOTALE
    assert len(bersaglio_finto.arrivi) == 2 + RAPIDA_TOTALE


async def test_il_recupero_della_password_non_toglie_la_sospensione(
    utente, amministratore, client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ADM-01 e RF-ACC-03: il recupero della password non rimuove la sospensione. La nuova
    password dà 403 ACCOUNT_SOSPESO; quella vecchia non vale più, quindi 401 CREDENZIALI_ERRATE.
    """
    id_utente = await _id_corrente(utente)
    assert (await _sospendi(amministratore, id_utente)).status_code == 200
    token = await _token_di_recupero(client, posta, EMAIL)

    reimpostazione = await client.post(
        "/api/account/reimpostazione", json={"token": token, "password": NUOVA_PASSWORD}
    )

    assert reimpostazione.status_code == 204, reimpostazione.text
    assert errore_di(await accedi(client, EMAIL, NUOVA_PASSWORD), 403)["codice"] == (
        "ACCOUNT_SOSPESO"
    )
    assert errore_di(await accedi(client, EMAIL, PASSWORD), 401)["codice"] == "CREDENZIALI_ERRATE"


async def test_riattivazione_ridà_accesso_con_gli_stessi_bersagli_e_campagne(
    utente, amministratore, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-ADM-01, RNF-RIS-03 e contratto #16 (Utenti): i dati restano durante la sospensione.
    Riattivato, l'utente accede di nuovo e vede gli stessi bersagli, la stessa campagna, i
    tentativi e il report di prima.
    """
    await imposta_frequenza(sessione, 1000)
    id_utente = await _id_corrente(utente)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = (await avvia(utente, id_bersaglio))["id"]
    assert (await attendi_fine(utente, id_campagna))["stato"] == "CONCLUSA"
    prima = await _vista_dell_utente(utente, id_bersaglio, id_campagna)
    assert len(prima["tentativi"]) == RAPIDA_TOTALE

    assert (await _sospendi(amministratore, id_utente)).status_code == 200
    assert errore_di(await accedi(utente, EMAIL, PASSWORD), 403)["codice"] == "ACCOUNT_SOSPESO"
    assert (await _riattiva(amministratore, id_utente)).status_code == 200

    assert (await accedi(utente, EMAIL, PASSWORD)).status_code == 200
    assert await _vista_dell_utente(utente, id_bersaglio, id_campagna) == prima


async def test_riattivazione_non_riapre_le_sessioni_di_prima(utente, amministratore) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): la sospensione chiude le sessioni per sempre. Dopo la
    riattivazione serve un nuovo accesso: un browser rimasto aperto non rientra da solo.
    """
    id_utente = await _id_corrente(utente)
    assert (await _sospendi(amministratore, id_utente)).status_code == 200
    assert (await _riattiva(amministratore, id_utente)).status_code == 200

    risposta = await utente.get("/api/account/corrente")

    assert errore_di(risposta, 401)["codice"] == "NON_AUTENTICATO"


async def test_gia_sospeso_o_riattivato_risponde_200_senza_effetti_e_senza_audit(
    utente, amministratore, sessione: AsyncSession
) -> None:
    """Contratto #16 (Utenti): sospendere un account già sospeso, o riattivarne uno già attivo,
    risponde 200 con lo stato invariato e non scrive una voce di audit.
    """
    id_utente = await _id_corrente(utente)
    assert (await _sospendi(amministratore, id_utente)).status_code == 200

    gia_sospeso = await _sospendi(amministratore, id_utente)

    assert gia_sospeso.status_code == 200, gia_sospeso.text
    assert gia_sospeso.json()["stato"] == "SOSPESO"
    assert len(await _voci_di(sessione, "SOSPENSIONE_ACCOUNT")) == 1
    assert (await _riattiva(amministratore, id_utente)).status_code == 200

    gia_attivo = await _riattiva(amministratore, id_utente)

    assert gia_attivo.status_code == 200, gia_attivo.text
    assert gia_attivo.json()["stato"] == "ATTIVO"
    assert len(await _voci_di(sessione, "RIATTIVAZIONE_ACCOUNT")) == 1


async def test_utente_inesistente_risponde_404(
    utente, amministratore, sessione: AsyncSession
) -> None:
    """Contratto #16 (Utenti): sospensione e riattivazione di un id inesistente rispondono 404
    NON_TROVATO e non scrivono audit. Prima si verifica che le stesse operazioni funzionino per
    un utente vero, così il 404 non può venire da un'operazione mancante.
    """
    id_utente = await _id_corrente(utente)
    assert (await _sospendi(amministratore, id_utente)).status_code == 200
    assert (await _riattiva(amministratore, id_utente)).status_code == 200
    inesistente = str(uuid.uuid4())

    for risposta in (
        await _sospendi(amministratore, inesistente),
        await _riattiva(amministratore, inesistente),
    ):
        assert errore_di(risposta, 404)["codice"] == "NON_TROVATO"
    assert len(await _voci_di(sessione, "SOSPENSIONE_ACCOUNT")) == 1
    assert len(await _voci_di(sessione, "RIATTIVAZIONE_ACCOUNT")) == 1


async def test_amministratore_non_puo_sospendere_se_stesso(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): sospendere il proprio account risponde 409
    ACCOUNT_PROPRIO; l'account resta attivo e non c'è audit.
    """
    id_admin = await _id_corrente(amministratore)

    risposta = await _sospendi(amministratore, id_admin)

    assert errore_di(risposta, 409)["codice"] == "ACCOUNT_PROPRIO"
    assert (await _voce(amministratore, EMAIL_AMMINISTRATORE))["stato"] == "ATTIVO"
    assert await _voci_di(sessione, "SOSPENSIONE_ACCOUNT") == []


async def test_amministratore_sospende_un_altro_amministratore_che_non_puo_accedere(
    amministratore, client: httpx.AsyncClient, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): un amministratore sospende un altro amministratore,
    che poi non accede (403 ACCOUNT_SOSPESO) finché non viene riattivato.
    """
    await _crea_amministratore(sessione, orologio, EMAIL_SECONDO_AMMINISTRATORE)
    id_altro = (await _voce(amministratore, EMAIL_SECONDO_AMMINISTRATORE))["id"]

    assert (await _sospendi(amministratore, id_altro)).status_code == 200
    accesso = await accedi(client, EMAIL_SECONDO_AMMINISTRATORE, PASSWORD)
    assert errore_di(accesso, 403)["codice"] == "ACCOUNT_SOSPESO"

    assert (await _riattiva(amministratore, id_altro)).status_code == 200
    riaccesso = await accedi(client, EMAIL_SECONDO_AMMINISTRATORE, PASSWORD)
    assert riaccesso.status_code == 200, riaccesso.text
    assert riaccesso.json()["ruolo"] == "AMMINISTRATORE"


async def test_riattivazione_e_sospensione_contemporanee_dello_stesso_utente_riescono(
    utente,
    amministratore,
    sessione: AsyncSession,
) -> None:
    """RF-ADM-01 e RF-ADM-03: la riattivazione e la sospensione dello stesso account arrivano
    insieme. Si mettono in fila sulla riga dell'utente, occupata dal test, e poi vanno a buon fine
    una dopo l'altra: nessuna delle due si perde e il registro le annota entrambe.
    """
    id_utente = await _id_corrente(utente)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)
    await sessione.execute(
        text("SELECT 1 FROM utente WHERE id = CAST(:id AS uuid) FOR UPDATE"), {"id": id_utente}
    )
    richieste = []
    async with asyncio.timeout(30):
        for operazione in (_riattiva, _sospendi):
            richieste.append(asyncio.create_task(operazione(amministratore, id_utente)))
            while True:
                if await sessione.scalar(text(CONNESSIONI_IN_ATTESA)) == len(richieste):
                    break
                await asyncio.sleep(0.02)
        await sessione.commit()

        risposte = await asyncio.gather(*richieste)

    assert [risposta.status_code for risposta in risposte] == [200, 200], [
        risposta.text for risposta in risposte
    ]
    assert (await _voce(amministratore, EMAIL))["stato"] == "SOSPESO"
    assert len(await _voci_di(sessione, "RIATTIVAZIONE_ACCOUNT")) == 1
    assert len(await _voci_di(sessione, "SOSPENSIONE_ACCOUNT")) == 1


async def test_due_amministratori_che_si_sospendono_a_vicenda_ne_lasciano_uno(
    amministratore,
    app: FastAPI,
    sessione: AsyncSession,
    orologio: OrologioFinto,
) -> None:
    """RF-ADM-01 e contratto #16 (Utenti): due amministratori che si sospendono a vicenda nello
    stesso momento: uno solo ci riesce, e resta sempre un amministratore attivo. L'altro riceve
    401 (la sua sessione non vale più) o 409 ULTIMO_AMMINISTRATORE. Ripetuto più volte, con la
    riattivazione dell'escluso in mezzo.
    """
    await _crea_amministratore(sessione, orologio, EMAIL_SECONDO_AMMINISTRATORE)
    id_primo = await _id_corrente(amministratore)
    async with client_su(app) as secondo, asyncio.timeout(60):
        for _ in range(RIPETIZIONI_CONCORRENZA):
            assert (
                await accedi(amministratore, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
            ).status_code == 200
            assert (
                await accedi(secondo, EMAIL_SECONDO_AMMINISTRATORE, PASSWORD)
            ).status_code == 200
            id_secondo = (await _voce(amministratore, EMAIL_SECONDO_AMMINISTRATORE))["id"]
            voci_prima = len(await _voci_di(sessione, "SOSPENSIONE_ACCOUNT"))

            risposte = await asyncio.gather(
                _sospendi(amministratore, id_secondo),
                _sospendi(secondo, id_primo),
            )

            codici = sorted(risposta.status_code for risposta in risposte)
            assert codici in ([200, 401], [200, 409]), [risposta.text for risposta in risposte]
            perdente = next(risposta for risposta in risposte if risposta.status_code != 200)
            atteso = "NON_AUTENTICATO" if perdente.status_code == 401 else "ULTIMO_AMMINISTRATORE"
            assert errore_di(perdente, perdente.status_code)["codice"] == atteso
            vince_il_primo = risposte[0].status_code == 200
            vincitore = amministratore if vince_il_primo else secondo
            email_vincitore, email_perdente = (
                (EMAIL_AMMINISTRATORE, EMAIL_SECONDO_AMMINISTRATORE)
                if vince_il_primo
                else (EMAIL_SECONDO_AMMINISTRATORE, EMAIL_AMMINISTRATORE)
            )

            assert len(await _voci_di(sessione, "SOSPENSIONE_ACCOUNT")) == voci_prima + 1
            attivi = [
                voce["email"]
                for voce in await _elenco(vincitore, limite=200)
                if voce["ruolo"] == "AMMINISTRATORE" and voce["stato"] == "ATTIVO"
            ]
            assert attivi == [email_vincitore]
            await imposta_stato(sessione, email_perdente, StatoAccount.ATTIVO)


async def test_sospensione_e_riattivazione_annotate_con_id_dell_utente_e_mai_con_l_email(
    utente, amministratore, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RF-ADM-03 e RNF-SIC-08 (contratto #16, audit): la sospensione e la riattivazione danno una
    voce ciascuna, con autore l'amministratore, l'id dell'utente nei dettagli, l'istante del
    tempo simulato e nessuna email.
    """
    id_utente = await _id_corrente(utente)
    id_admin = await _id_corrente(amministratore)
    assert (await _sospendi(amministratore, id_utente)).status_code == 200
    assert (await _riattiva(amministratore, id_utente)).status_code == 200

    for azione in ("SOSPENSIONE_ACCOUNT", "RIATTIVAZIONE_ACCOUNT"):
        voci = await _voci_di(sessione, azione)
        assert len(voci) == 1, azione
        voce = voci[0]
        assert str(voce["autore_id"]) == id_admin, azione
        assert str(id_utente) in voce["dettagli"], azione
        assert EMAIL not in voce["dettagli"], azione
        assert "@" not in voce["dettagli"], azione
        assert voce["istante"] == orologio.adesso(), azione
