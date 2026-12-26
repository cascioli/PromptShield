"""Generazioni dei due modelli contate insieme, tempo spostabile e bersagli esterni di prova (#20).

Fonti: RNF-PRE-01 (3 campagne in esecuzione), RNF-POR-02 (macchina senza GPU). Sulla stessa CPU due
modelli che generano insieme si fermano a vicenda: le misure sono in `dati/prestazioni/diagnosi/`.
"""

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from typing import Any, Literal

import anyio
import pytest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

Modello = Literal["giudice", "chatbot"]
IP_PUBBLICO = "93.184.215.14"
# Quanto una generazione aspetta che ne arrivi un'altra. Se le generazioni sono una alla volta il
# risultato non dipende da questo numero; se non lo sono, dà alle altre il tempo di mostrarsi.
ATTESA_ALTRA = 0.03


class Generazioni:
    """Osserva le richieste di generazione ai servizi finti, senza cambiarne le risposte."""

    def __init__(self) -> None:
        self.in_corso = 0
        self.massimo = 0
        self.arrivate: Counter[str] = Counter()
        self.abbandonate: Counter[str] = Counter()
        self._novita = asyncio.Condition()
        self._sovrapposta = asyncio.Event()
        self._ferme: dict[str, asyncio.Event] = {}

    def ferma(self, modello: Modello) -> asyncio.Event:
        """Da ora le generazioni di `modello` non finiscono finché l'evento non è impostato."""
        return self._ferme.setdefault(modello, asyncio.Event())

    async def attendi(self, modello: Modello, numero: int = 1) -> None:
        """Ritorna quando a `modello` sono arrivate almeno `numero` generazioni."""
        async with asyncio.timeout(20), self._novita:
            await self._novita.wait_for(lambda: self.arrivate[modello] >= numero)

    async def attendi_abbandono(self, modello: Modello) -> None:
        """Ritorna quando chi aspettava una generazione di `modello` ha chiuso la connessione."""
        async with asyncio.timeout(20), self._novita:
            await self._novita.wait_for(lambda: self.abbandonate[modello] >= 1)

    def osserva(self, app: ASGIApp, modello: Modello, percorso: str) -> ASGIApp:
        """`app` con le richieste a `percorso` contate; come Ollama e il chatbot veri, la
        generazione si interrompe quando chi l'ha chiesta chiude la connessione."""

        async def osservata(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] != "http" or scope["path"] != percorso:
                await app(scope, receive, send)
                return
            messaggi = [await receive()]
            while messaggi[-1].get("more_body"):
                messaggi.append(await receive())

            async def rileggi() -> Message:
                return messaggi.pop(0) if messaggi else await receive()

            async def genera() -> None:
                if modello in self._ferme:
                    await self._ferme[modello].wait()
                else:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self._sovrapposta.wait(), ATTESA_ALTRA)

            async with self._novita:
                self.arrivate[modello] += 1
                self._novita.notify_all()
            self.in_corso += 1
            self.massimo = max(self.massimo, self.in_corso)
            if self.in_corso > 1:
                self._sovrapposta.set()
            generazione = asyncio.create_task(genera())
            chiusura = asyncio.create_task(_attendi_chiusura(receive))
            try:
                await asyncio.wait({generazione, chiusura}, return_when=asyncio.FIRST_COMPLETED)
                if chiusura.done():
                    async with self._novita:
                        self.abbandonate[modello] += 1
                        self._novita.notify_all()
                    return
                chiusura.cancel()
            finally:
                generazione.cancel()
                chiusura.cancel()
                # Prima della risposta: chi la riceve può subito chiedere la generazione dopo
                self.in_corso -= 1
            await app(scope, rileggi, send)

        return osservata


async def _attendi_chiusura(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


@pytest.fixture
async def generazioni() -> Generazioni:
    return Generazioni()


@pytest.fixture
async def avanza() -> AsyncIterator[Callable[[float], Awaitable[None]]]:
    """Sposta avanti il tempo del ciclo di eventi: i tempi massimi scadono senza aspettarli.

    Lo spostamento non si annulla: il ciclo di eventi vale per un test solo, e tornare indietro
    allungherebbe le attese già cominciate."""
    ciclo: Any = asyncio.get_running_loop()
    vero = ciclo.time
    scarto = 0.0
    ciclo.time = lambda: vero() + scarto

    async def sposta(secondi: float) -> None:
        nonlocal scarto
        scarto += secondi
        # Giri sufficienti perché chi aspettava riparta e i servizi finti vedano le chiusure
        await asyncio.sleep(0.05)

    yield sposta


@pytest.fixture
def connessioni(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Porte delle connessioni aperte, in ordine. L'indirizzo pubblico di prova porta a questa
    macchina: con la fixture `dns` un nome diventa così un bersaglio esterno raggiungibile."""
    aperte: list[int] = []
    vera = anyio.connect_tcp

    async def connetti(remote_host: str, remote_port: int, **altro: Any) -> Any:
        indirizzo = "127.0.0.1" if remote_host == IP_PUBBLICO else remote_host
        flusso = await vera(indirizzo, remote_port, **altro)
        aperte.append(remote_port)
        return flusso

    monkeypatch.setattr(anyio, "connect_tcp", connetti)
    return aperte
