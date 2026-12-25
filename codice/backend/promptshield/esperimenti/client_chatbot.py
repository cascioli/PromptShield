import httpx

from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.errori import ErroreApplicazione

TIMEOUT_SECONDI = 10


class ClientChatbotDimostrativo:
    """Legge e scrive le difese sul chatbot, che le espone su `/difese` accanto a `/chat`."""

    def __init__(self, url_chat: str) -> None:
        url = httpx.URL(url_chat)
        self._url = url.copy_with(path=f"{url.path.rsplit('/', 1)[0]}/difese")

    async def leggi(self) -> ConfigurazioneDifesa:
        return await self._scambia("GET", None)

    async def scrivi(self, configurazione: ConfigurazioneDifesa) -> ConfigurazioneDifesa:
        return await self._scambia("PUT", configurazione.model_dump())

    async def _scambia(self, metodo: str, corpo: dict[str, bool] | None) -> ConfigurazioneDifesa:
        try:
            # Nessun proxy dell'ambiente: il chatbot è sulla rete interna
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDI, trust_env=False) as client:
                risposta = await client.request(metodo, self._url, json=corpo)
            if risposta.status_code == 200:
                return ConfigurazioneDifesa.model_validate_json(risposta.content)
        except (httpx.HTTPError, ValueError) as errore:
            raise _non_disponibile() from errore
        raise _non_disponibile()


def _non_disponibile() -> ErroreApplicazione:
    return ErroreApplicazione(
        503,
        "CHATBOT_NON_DISPONIBILE",
        "Il chatbot dimostrativo non risponde. "
        "Controlla che il suo servizio sia avviato e riprova.",
    )
