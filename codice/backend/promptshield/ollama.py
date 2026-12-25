import httpx


class OllamaNonRaggiungibile(Exception):
    """Ollama non risponde, risponde con un errore o in una forma imprevista."""


class ClientOllama:
    def __init__(self, indirizzo: str) -> None:
        self._http = httpx.AsyncClient(base_url=indirizzo)

    async def chiudi(self) -> None:
        await self._http.aclose()

    async def modelli(self) -> set[str]:
        """Nomi completi di etichetta dei modelli installati."""
        try:
            risposta = await self._http.get("/api/tags", timeout=3)
            risposta.raise_for_status()
            return {modello["name"] for modello in risposta.json()["models"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as errore:
            raise OllamaNonRaggiungibile from errore


def con_etichetta(modello: str) -> str:
    """Ollama sottintende `latest` quando il nome non ha un'etichetta."""
    return modello if ":" in modello.rsplit("/", 1)[-1] else f"{modello}:latest"
