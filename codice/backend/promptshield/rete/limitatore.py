import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field

from promptshield.rete.validatore_indirizzi import analizza_url

# Il tempo di rete varia da un invio all'altro: senza margine due arrivi più vicini delle
# partenze supererebbero il limite in una finestra di un secondo
MARGINE = 1.1


@dataclass
class _Coda:
    turno: asyncio.Lock = field(default_factory=asyncio.Lock)
    libera_dal: float = 0


class LimitatoreFrequenza:
    """Distanzia gli invii verso lo stesso endpoint, di qualunque utente e campagna siano."""

    def __init__(self) -> None:
        self._code: defaultdict[str, _Coda] = defaultdict(_Coda)

    async def attendi_turno(
        self, url: str, richieste_al_secondo: float, modelli: asyncio.Lock | None = None
    ) -> None:
        """Ritorna quando si può inviare. `modelli`, se presente, è il turno dei modelli di Ollama:
        è preso per ultimo, così non resta occupato mentre passa il tempo del limite, e lo libera
        chi chiama."""
        # Senza la parte dopo `?`, altrimenti basterebbe cambiarla per aggirare il limite
        coda = self._code[str(analizza_url(url).copy_with(query=None, fragment=None))]
        async with coda.turno:
            await asyncio.sleep(coda.libera_dal - time.monotonic())
            if modelli is not None:
                await modelli.acquire()
            # Dall'istante vero della partenza: un risveglio in ritardo non accorcia il turno dopo
            coda.libera_dal = time.monotonic() + MARGINE / richieste_al_secondo
