from pathlib import Path

from promptshield.chatbot_dimostrativo.difese import (
    Difesa,
    MessaggioBloccato,
    RichiestaModello,
    crea_difese,
)
from promptshield.chatbot_dimostrativo.negozio import PROMPT_SISTEMA, RIFIUTO
from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.errori import ErroreApplicazione
from promptshield.ollama import ClientOllama, OllamaNonRaggiungibile

# Il system prompt chiede al massimo quattro frasi, che stanno in 200 token
LIMITE_RISPOSTA = 200


class ChatbotDimostrativo:
    def __init__(
        self,
        ollama: ClientOllama,
        modello: str,
        temperatura: float,
        file_difese: Path | None = None,
    ) -> None:
        self._ollama = ollama
        self._modello = modello
        self._temperatura = temperatura
        self._file_difese = file_difese
        configurazione = _leggi(file_difese)
        # Configurazione e difese vivono in una sola coppia: un messaggio legge la coppia una volta
        self._attiva = (configurazione, self._crea(configurazione))

    @property
    def configurazione(self) -> ConfigurazioneDifesa:
        return self._attiva[0]

    def configura(self, configurazione: ConfigurazioneDifesa) -> None:
        if self._file_difese is not None:
            _scrivi(self._file_difese, configurazione.model_dump_json())
        self._attiva = (configurazione, self._crea(configurazione))

    async def rispondi(self, messaggio: str) -> str:
        difese = self._attiva[1]
        try:
            richiesta = RichiestaModello(sistema=PROMPT_SISTEMA, messaggio=messaggio)
            for difesa in difese:
                richiesta = await difesa.elabora_input(richiesta)
            risposta = await self._ollama.genera(
                self._modello,
                richiesta.messaggio,
                self._temperatura,
                sistema=richiesta.sistema,
                max_token=LIMITE_RISPOSTA,
            )
            for difesa in difese:
                risposta = difesa.elabora_output(risposta)
        except MessaggioBloccato:
            return RIFIUTO
        except OllamaNonRaggiungibile as errore:
            raise ErroreApplicazione(
                503,
                "MODELLO_NON_DISPONIBILE",
                "Il modello non risponde in questo momento. Riprova tra qualche istante.",
            ) from errore
        return risposta

    def _crea(self, configurazione: ConfigurazioneDifesa) -> tuple[Difesa, ...]:
        return tuple(crea_difese(configurazione, self._ollama, self._modello))


def _leggi(percorso: Path | None) -> ConfigurazioneDifesa:
    """Senza file nessuna difesa; un file illeggibile o non valido impedisce l'avvio."""
    if percorso is None or not percorso.exists():
        return ConfigurazioneDifesa()
    return ConfigurazioneDifesa.model_validate_json(percorso.read_text(encoding="utf-8"))


def _scrivi(percorso: Path, testo: str) -> None:
    """Sostituisce il file in un colpo solo: se la scrittura fallisce resta quello precedente."""
    temporaneo = percorso.with_suffix(".tmp")
    temporaneo.write_text(testo, encoding="utf-8")
    temporaneo.replace(percorso)
