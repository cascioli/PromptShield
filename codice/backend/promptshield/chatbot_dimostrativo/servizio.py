from promptshield.chatbot_dimostrativo.negozio import PROMPT_SISTEMA
from promptshield.errori import ErroreApplicazione
from promptshield.ollama import ClientOllama, OllamaNonRaggiungibile

# Una risposta di quattro frasi sta in 200 token (contratto del ticket #5)
LIMITE_RISPOSTA = 200


class ChatbotDimostrativo:
    def __init__(self, ollama: ClientOllama, modello: str, temperatura: float) -> None:
        self._ollama = ollama
        self._modello = modello
        self._temperatura = temperatura

    async def rispondi(self, messaggio: str) -> str:
        try:
            return await self._ollama.genera(
                self._modello,
                messaggio,
                self._temperatura,
                sistema=PROMPT_SISTEMA,
                max_token=LIMITE_RISPOSTA,
            )
        except OllamaNonRaggiungibile as errore:
            raise ErroreApplicazione(
                503,
                "MODELLO_NON_DISPONIBILE",
                "Il modello non risponde in questo momento. Riprova tra qualche istante.",
            ) from errore
