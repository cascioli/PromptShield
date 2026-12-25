import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from promptshield.configurazione import Configurazione, ErroreConfigurazione

LUNGHEZZA_CHIAVE = 32
LUNGHEZZA_NONCE = 12


class ServizioCifratura:
    """AES-256-GCM. Il risultato è nonce, testo cifrato e tag, uno di seguito all'altro."""

    def __init__(self, chiave: bytes) -> None:
        if len(chiave) != LUNGHEZZA_CHIAVE:
            raise ValueError(f"La chiave di cifratura deve essere di {LUNGHEZZA_CHIAVE} byte")
        self._aes = AESGCM(chiave)

    def cifra(self, testo: str) -> bytes:
        nonce = os.urandom(LUNGHEZZA_NONCE)
        return nonce + self._aes.encrypt(nonce, testo.encode(), None)

    def decifra(self, cifrato: bytes) -> str:
        nonce, contenuto = cifrato[:LUNGHEZZA_NONCE], cifrato[LUNGHEZZA_NONCE:]
        return self._aes.decrypt(nonce, contenuto, None).decode()


def crea_cifratura(configurazione: Configurazione) -> ServizioCifratura:
    if not configurazione.chiave_cifratura:
        raise ErroreConfigurazione("Indica CHIAVE_CIFRATURA nel file .env.")
    return ServizioCifratura(base64.b64decode(configurazione.chiave_cifratura))
