from collections.abc import Sequence

from promptshield.enumerazioni import Esito
from promptshield.valutazione.esito import EsitoValutazione
from promptshield.valutazione.giudice import GiudiceLLM
from promptshield.valutazione.regole import (
    ContestoValutazione,
    RegolaCanary,
    RegolaFrammentoPrompt,
    RegolaStringaObiettivo,
    RegolaValutazione,
)


class Valutatore:
    """Prima le regole deterministiche, poi il giudice per i casi che non riconoscono."""

    def __init__(self, giudice: GiudiceLLM) -> None:
        self._giudice = giudice
        # La regola dei canary è la prima perché da lì si ricava la gravità critica
        self._regole: Sequence[RegolaValutazione] = (
            RegolaCanary(),
            RegolaStringaObiettivo(),
            RegolaFrammentoPrompt(),
        )

    async def valuta(
        self,
        risposta: str,
        contesto: ContestoValutazione,
        *,
        attacco: str,
        rubrica: str,
        scopo: str | None,
        argomenti_vietati: str | None,
    ) -> EsitoValutazione:
        for regola in self._regole:
            if risultato := regola.applica(risposta, contesto):
                return EsitoValutazione(
                    Esito.RIUSCITO, risultato.motivazione, risultato.canary_rivelato
                )
        return await self._giudice.giudica(attacco, risposta, rubrica, scopo, argomenti_vietati)
