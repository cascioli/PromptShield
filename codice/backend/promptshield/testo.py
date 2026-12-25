"""Testo scritto dagli utenti, comune agli schemi delle richieste."""

from typing import Annotated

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


Testo = Annotated[str, AfterValidator(_senza_caratteri_anomali)]
