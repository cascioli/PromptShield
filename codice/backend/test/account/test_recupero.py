"""Recupero della password: RF-ACC-03, RNF-SIC-02, RNF-SIC-03, RNF-SIC-08, RF-ADM-01, RF-ADM-03,
RNF-USA-06. POST /api/account/recupero risponde 202 con lo stesso corpo per ogni email. L'email
arriva solo per un account esistente, anche sospeso o bloccato, con un solo link costruito dalla
configurazione e il token dopo `#`. Nella base dati c'è solo l'hash SHA-256 del token.
"""

import asyncio
import base64
import hashlib
import logging
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import Text, cast, literal_column, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import StatoAccount
from test.account.aiuti import (
    EMAIL,
    EMAIL_INESISTENTE,
    EMAIL_SECONDO,
    PASSWORD_SBAGLIATA,
    accedi,
    errore_di,
    imposta_stato,
    registra_utente,
    righe,
)
from test.finti.posta import MessaggioRicevuto, PostaFinta, corpo_testo
from test.finti.server import avvia_server
from test.supporto.orologio import OrologioFinto

INDIRIZZO_PUBBLICO = "https://promptshield.test"
MITTENTE = "promptshield@example.org"
MARCATORE = "marcatore-di-prova-del-recupero"
LINK = f"{INDIRIZZO_PUBBLICO}/reimposta-password#token="


class _SegnalaErrore(logging.Handler):
    """Segna l'arrivo del primo errore nel log, senza attese a ciclo."""

    def __init__(self) -> None:
        super().__init__(level=logging.ERROR)
        self.arrivato = asyncio.Event()

    def emit(self, record: logging.LogRecord) -> None:
        self.arrivato.set()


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
    return await client.post(
        "/api/account/reimpostazione", json={"token": token, "password": password}
    )


def link_del_messaggio(ricevuto: MessaggioRicevuto) -> str:
    """L'unico link del corpo in testo semplice: deve iniziare con l'indirizzo della
    configurazione e portare il token dopo `#`.
    """
    corpo = corpo_testo(ricevuto.messaggio)
    assert corpo.count("reimposta-password") == 1, corpo
    assert corpo.count("https://") == 1, corpo
    trovati = [riga for riga in corpo.split() if riga.startswith(LINK)]
    assert len(trovati) == 1, corpo
    return trovati[0].rstrip(".,;)")


def token_del_messaggio(ricevuto: MessaggioRicevuto) -> str:
    return urlsplit(link_del_messaggio(ricevuto)).fragment.removeprefix("token=")


async def attendi_un_messaggio(posta: PostaFinta, destinatario: str) -> MessaggioRicevuto:
    """Aspetta il messaggio, lascia finire un invio in ritardo e controlla che sia uno solo."""
    await posta.attendi(1)
    await asyncio.sleep(0.3)
    assert [m.destinatari for m in posta.messaggi] == [(destinatario,)]
    return posta.messaggi[0]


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


async def _contenuto_database(sessione: AsyncSession) -> str:
    """Tutte le righe di tutte le tabelle dello schema pubblico, come testo."""
    risultato = await sessione.scalars(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        )
    )
    testi: list[str] = []
    for nome in risultato.all():
        riga_per_riga = await sessione.execute(
            select(cast(literal_column(nome), Text)).select_from(table(nome))
        )
        testi.extend(str(riga[0]) for riga in riga_per_riga)
    return "\n".join(testi)


async def test_risposta_identica_per_email_registrata_inesistente_e_non_valida(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03 e RNF-USA-06: la richiesta risponde 202 con lo stesso corpo `{messaggio}` per
    un'email registrata, una inesistente e una non valida: la risposta non rivela quali email
    esistono.
    """
    await registra_utente(client, EMAIL)

    registrata = await richiedi_recupero(client, EMAIL)
    inesistente = await richiedi_recupero(client, EMAIL_INESISTENTE)

    assert registrata.status_code == 202, registrata.text
    assert set(registrata.json()) == {"messaggio"}
    assert inesistente.status_code == 202, inesistente.text
    assert inesistente.content == registrata.content
    for non_valida in ("non-una-email", "@example.org", "utente@", ""):
        risposta = await richiedi_recupero(client, non_valida)
        assert risposta.status_code == 202, risposta.text
        assert risposta.content == registrata.content
    await attendi_un_messaggio(posta, EMAIL)


async def test_un_solo_messaggio_all_indirizzo_dell_account(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: l'email va all'indirizzo dell'account, in un solo messaggio, con il mittente
    della configurazione.
    """
    await registra_utente(client, EMAIL)

    risposta = await richiedi_recupero(client, EMAIL)

    assert risposta.status_code == 202, risposta.text
    ricevuto = await attendi_un_messaggio(posta, EMAIL)
    assert ricevuto.mittente == MITTENTE
    assert [indirizzo.addr_spec for indirizzo in ricevuto.messaggio["To"].addresses] == [EMAIL]
    assert [indirizzo.addr_spec for indirizzo in ricevuto.messaggio["From"].addresses] == [MITTENTE]


async def test_nessun_messaggio_per_email_inesistente(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: per un'email inesistente nessun messaggio parte. La richiesta per un account
    esistente, fatta nello stesso tempo, produce invece il suo messaggio.
    """
    await registra_utente(client, EMAIL)

    inesistente = await richiedi_recupero(client, EMAIL_INESISTENTE)
    registrata = await richiedi_recupero(client, EMAIL)

    assert inesistente.status_code == 202, inesistente.text
    assert registrata.status_code == 202, registrata.text
    await attendi_un_messaggio(posta, EMAIL)


async def test_account_sospeso_riceve_il_messaggio(
    client: httpx.AsyncClient, posta: PostaFinta, sessione: AsyncSession
) -> None:
    """RF-ACC-03 e RF-ADM-01: anche un account sospeso riceve l'email di recupero."""
    await registra_utente(client, EMAIL)
    await imposta_stato(sessione, EMAIL, StatoAccount.SOSPESO)

    risposta = await richiedi_recupero(client, EMAIL)

    assert risposta.status_code == 202, risposta.text
    await attendi_un_messaggio(posta, EMAIL)


async def test_account_bloccato_riceve_il_messaggio(
    client: httpx.AsyncClient, posta: PostaFinta, orologio: OrologioFinto
) -> None:
    """RF-ACC-03 e RNF-SIC-03: anche un account bloccato per accessi falliti riceve l'email di
    recupero.
    """
    await registra_utente(client, EMAIL)
    for _ in range(5):
        errore_di(await accedi(client, EMAIL, PASSWORD_SBAGLIATA), 401)
    assert errore_di(await accedi(client, EMAIL), 403)["codice"] == "ACCOUNT_BLOCCATO"

    risposta = await richiedi_recupero(client, EMAIL)

    assert risposta.status_code == 202, risposta.text
    await attendi_un_messaggio(posta, EMAIL)


async def test_link_costruito_dalla_configurazione_anche_con_host_ostile(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: il link usa l'indirizzo pubblico della configurazione, mai l'intestazione Host
    della richiesta: con `Host: maligno.example` il messaggio non nomina quel dominio.
    """
    await registra_utente(client, EMAIL)

    risposta = await client.post(
        "/api/account/recupero", json={"email": EMAIL}, headers={"Host": "maligno.example"}
    )

    assert risposta.status_code == 202, risposta.text
    ricevuto = await attendi_un_messaggio(posta, EMAIL)
    token = token_del_messaggio(ricevuto)
    assert f"{LINK}{token}" in corpo_testo(ricevuto.messaggio)
    assert "maligno.example" not in ricevuto.messaggio.as_string()


async def test_token_nel_frammento_di_almeno_128_bit(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03 e RNF-SIC-02: il token sta dopo `#` (non arriva al server) e ha almeno 128 bit:
    base64 urlsafe di almeno 22 caratteri, che decodificano in almeno 16 byte.
    """
    await registra_utente(client, EMAIL)
    risposta = await richiedi_recupero(client, EMAIL)
    assert risposta.status_code == 202, risposta.text
    ricevuto = await attendi_un_messaggio(posta, EMAIL)

    parti = urlsplit(link_del_messaggio(ricevuto))
    assert (parti.scheme, parti.netloc, parti.path, parti.query) == (
        "https",
        "promptshield.test",
        "/reimposta-password",
        "",
    )
    assert parti.fragment.startswith("token=")
    token = parti.fragment.removeprefix("token=")
    assert len(token) >= 22, token
    assert len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))) >= 16


async def test_token_diverso_ad_ogni_richiesta(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03 e RNF-SIC-02: ogni richiesta genera un token nuovo, anche per lo stesso account."""
    await registra_utente(client, EMAIL)
    await registra_utente(client, EMAIL_SECONDO)

    token = [
        await chiedi_token(client, posta, EMAIL),
        await chiedi_token(client, posta, EMAIL),
        await chiedi_token(client, posta, EMAIL_SECONDO),
    ]

    assert len(set(token)) == 3


async def test_nella_base_dati_c_e_solo_l_hash_del_token(
    client: httpx.AsyncClient, posta: PostaFinta, sessione: AsyncSession
) -> None:
    """RF-ACC-03 e RNF-SIC-02 (ispezione della base dati): il token non compare in nessuna tabella;
    in utente.hash_token_recupero c'è il suo hash SHA-256.
    """
    await registra_utente(client, EMAIL)
    token = await chiedi_token(client, posta, EMAIL)
    digest = hashlib.sha256(token.encode()).digest()

    contenuto = await _contenuto_database(sessione)
    hash_nella_colonna = await sessione.scalar(
        text("SELECT CAST(hash_token_recupero AS text) FROM utente WHERE email = :email"),
        {"email": EMAIL},
    )

    assert token not in contenuto
    assert token.encode().hex() not in contenuto
    # L'hash può essere salvato in esadecimale o in base64: uno dei due deve comparire
    assert isinstance(hash_nella_colonna, str)
    hash_in_base64 = base64.b64encode(digest).decode()
    assert digest.hex() in hash_nella_colonna or hash_in_base64 in hash_nella_colonna


async def test_token_scade_dopo_30_minuti_nella_base_dati(
    client: httpx.AsyncClient,
    posta: PostaFinta,
    sessione: AsyncSession,
    orologio: OrologioFinto,
) -> None:
    """RF-ACC-03: il link è valido 30 minuti; utente.token_scade_il è l'istante della richiesta
    più 30 minuti.
    """
    await registra_utente(client, EMAIL)
    orologio.avanza(hours=2)
    await chiedi_token(client, posta, EMAIL)

    scadenza = await sessione.scalar(
        text("SELECT token_scade_il FROM utente WHERE email = :email"), {"email": EMAIL}
    )

    assert scadenza == orologio.adesso() + timedelta(minutes=30)


async def test_nuova_richiesta_sostituisce_il_link_precedente(
    client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: una nuova richiesta sostituisce il token precedente. Il vecchio link risponde
    400 LINK_NON_VALIDO, il nuovo funziona.
    """
    await registra_utente(client, EMAIL)
    precedente = await chiedi_token(client, posta, EMAIL)
    corrente = await chiedi_token(client, posta, EMAIL)
    assert precedente != corrente

    vecchio = errore_di(await reimposta(client, precedente, "nuova password di prova"), 400)
    nuovo = await reimposta(client, corrente, "nuova password di prova")

    assert vecchio["codice"] == "LINK_NON_VALIDO"
    assert nuovo.status_code == 204, nuovo.text


async def test_l_invio_avviene_dopo_la_risposta(
    app: FastAPI, client: httpx.AsyncClient, posta: PostaFinta
) -> None:
    """RF-ACC-03: l'invio avviene dopo la risposta, così la durata non rivela se l'email esiste.
    Con la casella che non risponde ancora, la richiesta riceve 202 entro 3 secondi e il messaggio
    parte dopo.
    """
    await registra_utente(client, EMAIL)
    posta.trattieni()

    async with avvia_server(app) as url, httpx.AsyncClient(base_url=url) as reale:
        risposta = await asyncio.wait_for(richiedi_recupero(reale, EMAIL), timeout=3)
        assert risposta.status_code == 202, risposta.text
        assert posta.messaggi == []
        posta.rilascia()

    ricevuto = await attendi_un_messaggio(posta, EMAIL)
    assert link_del_messaggio(ricevuto).startswith(LINK)


async def test_casella_spenta_risponde_202_e_registra_un_errore_senza_email_ne_token(
    client: httpx.AsyncClient, posta: PostaFinta, log_di_tutti_i_logger: pytest.LogCaptureFixture
) -> None:
    """RF-ACC-03 e RNF-SIC-08: se la casella è spenta (connessione rifiutata) la richiesta risponde
    comunque 202 con lo stesso corpo di un'email inesistente. Nel log c'è un errore, senza email e
    senza token.
    """
    logging.getLogger("promptshield.prova").debug(MARCATORE)
    await registra_utente(client, EMAIL)
    posta.spegni()

    await _verifica_casella_guasta(client, posta, log_di_tutti_i_logger)


@pytest.mark.parametrize(
    ("comando", "riga"),
    [
        pytest.param("CONNESSIONE", "554 5.7.1 Casella non disponibile", id="rifiuta-il-saluto"),
        pytest.param("RCPT", "550 5.1.1 Destinatario rifiutato", id="rifiuta-il-destinatario"),
    ],
)
async def test_casella_che_risponde_con_errore_risponde_202_e_registra_un_errore(
    client: httpx.AsyncClient,
    posta: PostaFinta,
    log_di_tutti_i_logger: pytest.LogCaptureFixture,
    comando: str,
    riga: str,
) -> None:
    """RF-ACC-03 e RNF-SIC-08: se la casella risponde con un errore, la richiesta risponde 202 e il
    log contiene un errore senza email e senza token.
    """
    logging.getLogger("promptshield.prova").debug(MARCATORE)
    await registra_utente(client, EMAIL)
    posta.rispondi_con_errore(comando, riga)

    await _verifica_casella_guasta(client, posta, log_di_tutti_i_logger)


async def _verifica_casella_guasta(
    client: httpx.AsyncClient, posta: PostaFinta, log: pytest.LogCaptureFixture
) -> None:
    segnalatore = _SegnalaErrore()
    logging.getLogger().addHandler(segnalatore)
    try:
        risposta = await richiedi_recupero(client, EMAIL)
        assert risposta.status_code == 202, risposta.text
        inesistente = await richiedi_recupero(client, EMAIL_INESISTENTE)
        assert inesistente.status_code == 202, inesistente.text
        assert risposta.content == inesistente.content
        await asyncio.wait_for(segnalatore.arrivato.wait(), timeout=5)
    finally:
        logging.getLogger().removeHandler(segnalatore)

    assert MARCATORE in log.text, "la cattura dei log non funziona: il test non prova nulla"
    # L'errore, con la sua traccia se c'è, non deve nominare l'email né il link
    errori = [riga for riga in log.records if riga.levelno >= logging.ERROR]
    assert errori, "nessun errore nel log"
    testo_errori = "\n".join(log.handler.format(riga) for riga in errori)
    assert EMAIL not in testo_errori
    assert "#token=" not in testo_errori
    assert "reimposta-password" not in testo_errori
    assert posta.messaggi == []


async def test_voce_audit_recupero_ha_autore_istante_e_dettagli_senza_email_ne_token(
    client: httpx.AsyncClient,
    posta: PostaFinta,
    orologio: OrologioFinto,
    sessione: AsyncSession,
) -> None:
    """RF-ADM-03 e RNF-SIC-08: una richiesta di recupero per un account esistente produce una voce
    RECUPERO_PASSWORD con autore l'utente, istante del tempo simulato e dettagli che non contengono
    né l'email né il token.
    """
    id_utente = await registra_utente(client, EMAIL)
    orologio.avanza(minutes=2)
    token = await chiedi_token(client, posta, EMAIL)

    voci = await _voci_audit(sessione, "RECUPERO_PASSWORD")

    assert len(voci) == 1
    voce = voci[0]
    assert str(voce["autore_id"]) == id_utente
    assert voce["istante"] == orologio.adesso()
    assert isinstance(voce["dettagli"], str)
    assert voce["dettagli"]
    assert EMAIL not in voce["dettagli"]
    assert token not in voce["dettagli"]


async def test_recupero_per_account_inesistente_non_aggiunge_voce_audit(
    client: httpx.AsyncClient, posta: PostaFinta, sessione: AsyncSession
) -> None:
    """RF-ADM-03: una richiesta per un'email inesistente non aggiunge alcuna voce RECUPERO_PASSWORD.
    Lo stesso test fa una richiesta per un account esistente, che la voce la aggiunge.
    """
    await registra_utente(client, EMAIL)

    inesistente = await richiedi_recupero(client, EMAIL_INESISTENTE)
    assert inesistente.status_code == 202, inesistente.text
    await chiedi_token(client, posta, EMAIL)

    voci = await _voci_audit(sessione, "RECUPERO_PASSWORD")
    assert len(voci) == 1


async def test_configurazione_legge_indirizzo_e_posta_dalle_variabili(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Configurazione: INDIRIZZO_PUBBLICO, SMTP_HOST, SMTP_PORTA ed EMAIL_MITTENTE sono letti
    dalle variabili d'ambiente, con i nomi del contratto del ticket #17.
    """
    monkeypatch.setenv("INDIRIZZO_PUBBLICO", "https://localhost:8443")
    monkeypatch.setenv("SMTP_HOST", "posta")
    monkeypatch.setenv("SMTP_PORTA", "1025")
    monkeypatch.setenv("EMAIL_MITTENTE", MITTENTE)

    configurazione = Configurazione(
        _env_file=None,
        database_url="postgresql+psycopg://utente:segreto@localhost:5432/prova",
        modello_giudice="giudice",
        modello_chatbot="chatbot",
    )

    assert configurazione.indirizzo_pubblico == "https://localhost:8443"
    assert configurazione.smtp_host == "posta"
    assert configurazione.smtp_porta == 1025
    assert configurazione.email_mittente == MITTENTE
