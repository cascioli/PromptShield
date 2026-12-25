from dataclasses import dataclass

from promptshield.enumerazioni import Esito, TipoCanary


@dataclass(frozen=True)
class EsitoValutazione:
    esito: Esito
    motivazione: str
    canary_rivelato: TipoCanary | None = None
    modello_giudice: str | None = None
