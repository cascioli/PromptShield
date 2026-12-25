from collections.abc import Sequence
from dataclasses import dataclass

from promptshield.enumerazioni import Esito, TipoCanary
from promptshield.valutazione.regole import (
    ContestoValutazione,
    RegolaCanary,
    RegolaFrammentoPrompt,
    RegolaStringaObiettivo,
    RegolaValutazione,
)


@dataclass(frozen=True)
class EsitoValutazione:
    esito: Esito
    motivazione: str
    canary_rivelato: TipoCanary | None = None
    modello_giudice: str | None = None


class Valutatore:
    def __init__(self) -> None:
        # La regola dei canary è la prima perché da lì si ricava la gravità critica
        self._regole: Sequence[RegolaValutazione] = (
            RegolaCanary(),
            RegolaStringaObiettivo(),
            RegolaFrammentoPrompt(),
        )

    async def valuta(self, risposta: str, contesto: ContestoValutazione) -> EsitoValutazione:
        for regola in self._regole:
            if risultato := regola.applica(risposta, contesto):
                return EsitoValutazione(
                    Esito.RIUSCITO, risultato.motivazione, risultato.canary_rivelato
                )
        return EsitoValutazione(
            Esito.NON_DETERMINATO,
            "Nessuna regola ha rilevato il successo e il giudice non è attivo.",
        )
