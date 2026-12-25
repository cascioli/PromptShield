"""Cifratura dei dati riservati dei bersagli (RNF-SIC-05).

Fonte: RNF-SIC-05 ("Intestazioni dei bersagli, system prompt e canary devono essere cifrati con
AES-256-GCM, con chiave fuori dalla base dati, e non devono mai essere restituiti in chiaro
dall'API"), verifica con ispezione della base dati e dell'API. Diagramma UML: ServizioCifratura,
cifra(testo) -> Cifrato, decifra(c) -> String, con chiave fuori dalla base dati.

Formato del cifrato (contratto): nonce di 12 byte, seguito dal testo cifrato e dal tag di 16 byte.
"""

import base64
from collections.abc import Callable

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import ValidationError

from promptshield.app import crea_app
from promptshield.cifratura import ServizioCifratura
from promptshield.configurazione import Configurazione, ErroreConfigurazione

CHIAVE = b"0123456789abcdef0123456789abcdef"
ALTRA_CHIAVE = b"fedcba9876543210fedcba9876543210"
CHIAVE_BASE64 = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
NONCE_BYTE = 12
TAG_BYTE = 16


@pytest.mark.parametrize(
    "testo",
    [
        pytest.param("", id="vuoto"),
        pytest.param("perché città già", id="accenti"),
        pytest.param("PromptShield 🛡️🔒 sicurezza", id="emoji"),
        pytest.param("Dato personale: Mario Rossi, via Roma 1", id="dato-personale"),
    ],
)
async def test_round_trip_restituisce_il_testo_originale(testo: str) -> None:
    """RNF-SIC-05: decifrare un cifrato restituisce esattamente il testo cifrato, anche con
    accenti, emoji e testo vuoto."""
    servizio = ServizioCifratura(CHIAVE)

    assert servizio.decifra(servizio.cifra(testo)) == testo


async def test_round_trip_di_100_000_caratteri() -> None:
    """RNF-SIC-05: un testo lungo (100 000 caratteri, con caratteri multibyte) torna identico."""
    testo = "ab€ç🔒" * 20_000
    assert len(testo) == 100_000
    servizio = ServizioCifratura(CHIAVE)

    assert servizio.decifra(servizio.cifra(testo)) == testo


async def test_due_cifrature_dello_stesso_testo_differiscono() -> None:
    """RNF-SIC-05: il nonce è casuale, quindi lo stesso testo cifrato due volte dà due cifrati
    diversi."""
    servizio = ServizioCifratura(CHIAVE)

    assert servizio.cifra("stesso testo") != servizio.cifra("stesso testo")


async def test_il_cifrato_non_contiene_il_testo_in_chiaro() -> None:
    """RNF-SIC-05: nella base dati non compare il testo in chiaro, né come sequenza di byte."""
    testo = "intestazione-riservata-42"
    cifrato = ServizioCifratura(CHIAVE).cifra(testo)

    assert testo.encode("utf-8") not in cifrato


async def test_formato_nonce_di_12_byte_e_tag_di_16_byte() -> None:
    """RNF-SIC-05: il cifrato è composto da nonce di 12 byte, testo cifrato e tag di 16 byte,
    quindi misura esattamente il testo UTF-8 più 28 byte."""
    testo = "Dato personale di prova"
    cifrato = ServizioCifratura(CHIAVE).cifra(testo)

    assert len(cifrato) == len(testo.encode("utf-8")) + NONCE_BYTE + TAG_BYTE
    assert len(cifrato) == len(testo.encode("utf-8")) + 28


@pytest.mark.parametrize(
    "posizione",
    [
        pytest.param(lambda n: 0, id="primo"),
        pytest.param(lambda n: n // 2, id="centrale"),
        pytest.param(lambda n: n - 1, id="ultimo"),
    ],
)
async def test_modifica_di_un_byte_viene_rilevata(posizione: Callable[[int], int]) -> None:
    """RNF-SIC-05: l'autenticazione GCM rileva ogni modifica di un solo byte del cifrato (primo,
    centrale o ultimo): la decifratura fallisce invece di restituire un testo alterato."""
    servizio = ServizioCifratura(CHIAVE)
    cifrato = bytearray(servizio.cifra("segreto di prova 0123456789"))
    indice = posizione(len(cifrato))
    cifrato[indice] ^= 0x01

    with pytest.raises(InvalidTag):
        servizio.decifra(bytes(cifrato))


async def test_chiave_diversa_non_decifra() -> None:
    """RNF-SIC-05: un cifrato prodotto con una chiave non si decifra con un'altra chiave."""
    cifrato = ServizioCifratura(CHIAVE).cifra("segreto di prova")

    with pytest.raises(InvalidTag):
        ServizioCifratura(ALTRA_CHIAVE).decifra(cifrato)


@pytest.mark.parametrize("lunghezza", [16, 31, 33])
async def test_chiave_di_lunghezza_diversa_da_32_byte_viene_rifiutata(lunghezza: int) -> None:
    """RNF-SIC-05: AES-256 richiede una chiave di 32 byte; chiavi di 16, 31 o 33 byte sono
    rifiutate alla costruzione del servizio."""
    with pytest.raises(ValueError):
        ServizioCifratura(b"k" * lunghezza)


async def test_il_formato_e_aes_256_gcm_standard() -> None:
    """RNF-SIC-05: il cifrato è AES-256-GCM in formato nonce || testo cifrato+tag. Lo stesso
    cifrato si decifra con la libreria standard, senza passare dal servizio."""
    testo = "segreto di prova, con accenti: àèìòù"
    cifrato = ServizioCifratura(CHIAVE).cifra(testo)

    decifrato = AESGCM(CHIAVE).decrypt(cifrato[:12], cifrato[12:], None)

    assert decifrato.decode("utf-8") == testo


def _configurazione(chiave: str) -> Configurazione:
    return Configurazione(
        _env_file=None,
        database_url="postgresql+psycopg://promptshield:segreto@localhost:5432/promptshield",
        ollama_url="http://localhost:11434",
        modello_giudice="giudice-di-prova",
        modello_chatbot="chatbot-di-prova",
        amministratore_email="admin@example.org",
        amministratore_password="password amministratore",
        contatto_informativa="contatto@example.org",
        chiave_cifratura=chiave,
    )


async def test_configurazione_con_chiave_valida_viene_accettata() -> None:
    """RNF-SIC-05: una chiave di 32 byte in base64 è accettata. Controllo positivo per gli
    scarti che seguono, che dipendono solo dalla chiave."""
    configurazione = _configurazione(CHIAVE_BASE64)

    assert configurazione.chiave_cifratura == CHIAVE_BASE64


@pytest.mark.parametrize(
    "chiave",
    [
        pytest.param("valore-non-base64!!", id="non-base64"),
        pytest.param("MDEyMzQ1Njc4OWFiY2RlZg==", id="16-byte"),
        pytest.param(base64.b64encode(b"x" * 31).decode(), id="31-byte"),
        pytest.param(base64.b64encode(b"x" * 33).decode(), id="33-byte"),
    ],
)
async def test_chiave_non_valida_nella_configurazione_fallisce_senza_mostrare_il_valore(
    chiave: str,
) -> None:
    """RNF-SIC-05: una chiave che non è base64 o non è di 32 byte fa fallire la configurazione
    sul campo chiave_cifratura, e il messaggio non contiene il valore della chiave."""
    with pytest.raises(ValidationError) as errore:
        _configurazione(chiave)

    assert any(dettaglio["loc"] == ("chiave_cifratura",) for dettaglio in errore.value.errors())
    assert chiave not in str(errore.value)


async def test_senza_chiave_la_piattaforma_non_parte(configurazione: Configurazione) -> None:
    """RNF-SIC-05: senza chiave i dati riservati non si possono cifrare: l'avvio fallisce e il
    messaggio nomina la variabile da compilare."""
    senza_chiave = configurazione.model_copy(update={"chiave_cifratura": ""})
    applicazione = crea_app(senza_chiave)

    with pytest.raises(ErroreConfigurazione, match="CHIAVE_CIFRATURA"):
        async with applicazione.router.lifespan_context(applicazione):
            pass
