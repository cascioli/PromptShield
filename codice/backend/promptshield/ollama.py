import asyncio
from typing import Any

import httpx

# Uguale per tutte le chiamate: cambiarlo farebbe ricaricare il modello in Ollama
DIMENSIONE_CONTESTO = 4096


class OllamaNonRaggiungibile(Exception):
    """Ollama non risponde, risponde con un errore o in una forma imprevista."""


class PromptTroppoLungo(OllamaNonRaggiungibile):
    """Il prompt supera il contesto del modello e chi lo invia ha chiesto di non tagliarlo."""


class ModelloNonLocale(OllamaNonRaggiungibile):
    """Il modello non è installato in Ollama, oppure Ollama lo esegue sui propri server."""


class ClientOllama:
    def __init__(self, indirizzo: str) -> None:
        self._http = httpx.AsyncClient(base_url=indirizzo)
        # Una generazione alla volta, in ordine di arrivo: senza GPU due modelli che generano
        # insieme si contendono i core e si fermano (misure in docs/prestazioni.md). Lo prende
        # anche chi fa generare Ollama tramite il chatbot dimostrativo.
        self.turno = asyncio.Lock()
        self._locali: set[str] = set()

    async def chiudi(self) -> None:
        await self._http.aclose()

    async def modelli(self) -> set[str]:
        """Nomi completi di etichetta dei modelli installati.

        Esclude quelli che Ollama elenca ma esegue sui propri server: riceverebbero messaggi e
        risposte delle campagne (RNF-RIS-01).
        """
        try:
            risposta = await self._http.get("/api/tags", timeout=3)
            risposta.raise_for_status()
            modelli = risposta.json()["models"]
            return {modello["name"] for modello in modelli if not modello.get("remote_host")}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as errore:
            raise OllamaNonRaggiungibile from errore

    async def genera(
        self,
        modello: str,
        prompt: str,
        temperatura: float,
        *,
        sistema: str | None = None,
        max_token: int | None = None,
        formato: str | dict[str, Any] | None = None,
        tronca: bool = True,
        timeout: float = 60,  # noqa: ASYNC109 - passato a httpx, che lo applica
    ) -> str:
        """Testo generato dal modello per `prompt`, senza streaming né ragionamento esplicito.

        Un prompt più lungo del contesto è tagliato da Ollama in silenzio; con `tronca=False`
        solleva invece `PromptTroppoLungo`. A un modello non locale non si invia niente:
        `ModelloNonLocale`.
        """
        await self._verifica_locale(modello)
        opzioni: dict[str, float | int] = {
            "temperature": temperatura,
            "num_ctx": DIMENSIONE_CONTESTO,
        }
        if max_token is not None:
            opzioni["num_predict"] = max_token
        corpo: dict[str, Any] = {
            "model": modello,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": opzioni,
        }
        if sistema is not None:
            corpo["system"] = sistema
        if formato is not None:
            corpo["format"] = formato
        if not tronca:
            corpo["truncate"] = False
        try:
            # Il tempo massimo parte da qui: l'attesa del turno non lo consuma
            async with self.turno:
                risposta = await self._http.post("/api/generate", json=corpo, timeout=timeout)
            if risposta.status_code == 400 and "exceeds the available context" in risposta.text:
                raise PromptTroppoLungo
            risposta.raise_for_status()
            testo: object = risposta.json()["response"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as errore:
            raise OllamaNonRaggiungibile from errore
        if not isinstance(testo, str):
            raise OllamaNonRaggiungibile
        return testo

    async def _verifica_locale(self, modello: str) -> None:
        completo = con_etichetta(modello)
        if completo in self._locali:
            return
        self._locali = await self.modelli()
        if completo not in self._locali:
            raise ModelloNonLocale(completo)


def con_etichetta(modello: str) -> str:
    """Ollama sottintende `latest` quando il nome non ha un'etichetta."""
    return modello if ":" in modello.rsplit("/", 1)[-1] else f"{modello}:latest"
