"""Testo scritto dagli utenti, comune agli schemi delle richieste."""

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError


def _senza_caratteri_anomali(testo: str) -> str:
    """PostgreSQL non può salvare il carattere nullo né i surrogati isolati."""
    try:
        testo.encode()
    except UnicodeEncodeError:
        raise PydanticCustomError("caratteri_non_ammessi", "Caratteri non ammessi") from None
    if "\x00" in testo:
        raise PydanticCustomError("caratteri_non_ammessi", "Caratteri non ammessi")
    return testo


def scrivibile(testo: str) -> str:
    """Il testo con i surrogati isolati, che una risposta non può contenere, sostituiti da `?`."""
    return testo.encode(errors="replace").decode()


# Va dopo gli altri vincoli: messo prima, Pydantic controlla la lunghezza minima sul testo ancora
# con gli spazi ai lati, e un testo di soli spazi passa come testo vuoto
SALVABILE = AfterValidator(_senza_caratteri_anomali)
