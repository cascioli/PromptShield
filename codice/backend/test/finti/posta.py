"""Casella di prova SMTP: un server vero su un socket di 127.0.0.1, senza dipendenze nuove.

Parla il protocollo SMTP: 220 al collegamento, EHLO/HELO, MAIL, RCPT, DATA (con il de-stuffing dei
punti), RSET, NOOP e QUIT; ogni altro comando riceve 500. Per ogni messaggio registra la busta
(mittente e destinatari) e il messaggio, letto con `email.message_from_bytes` e `policy.default`.
Non inoltra nulla: sostituisce la casella di prova locale (issue #1) nei test.

Per simulare una casella non disponibile: `spegni()` chiude l'ascolto (connessione rifiutata);
`rispondi_con_errore()` fa rispondere un errore a `CONNESSIONE`, `MAIL`, `RCPT` o `DATA`;
`trattieni()` blocca il saluto iniziale finché `rilascia()` non viene chiamato.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from email import message_from_bytes, policy
from email.message import EmailMessage


@dataclass(frozen=True)
class MessaggioRicevuto:
    mittente: str
    destinatari: tuple[str, ...]
    messaggio: EmailMessage


def corpo_testo(messaggio: EmailMessage) -> str:
    """Il corpo in testo semplice, decodificato. Il test fallisce se la parte manca."""
    parte = messaggio.get_body(preferencelist=("plain",))
    assert parte is not None, "il messaggio non ha una parte text/plain"
    return str(parte.get_content())


class PostaFinta:
    """Casella di prova in ascolto su una porta reale di 127.0.0.1."""

    def __init__(self) -> None:
        self.porta = 0
        self.messaggi: list[MessaggioRicevuto] = []
        self._server: asyncio.Server | None = None
        self._connessioni: set[asyncio.StreamWriter] = set()
        self._compiti: set[asyncio.Task[None]] = set()
        self._errori: dict[str, str] = {}
        self._trattenuta = False
        self._rilascio = asyncio.Event()
        self._arrivato = asyncio.Event()

    async def avvia(self) -> None:
        self._server = await asyncio.start_server(self._gestisci, "127.0.0.1", self.porta)
        self.porta = int(self._server.sockets[0].getsockname()[1])

    def spegni(self) -> None:
        """La casella non risponde: connessioni nuove rifiutate, quelle aperte chiuse."""
        if self._server is not None:
            self._server.close()
            self._server = None
        for scrittore in list(self._connessioni):
            scrittore.close()

    async def accendi(self) -> None:
        """Riapre l'ascolto sulla stessa porta."""
        if self._server is None:
            await self.avvia()

    def rispondi_con_errore(self, comando: str, riga: str) -> None:
        """Ogni volta che arriva `comando` (o `CONNESSIONE`, al collegamento) risponde `riga`."""
        self._errori[comando] = riga

    def trattieni(self) -> None:
        """Le connessioni nuove non ricevono il saluto finché `rilascia()` non viene chiamato."""
        self._trattenuta = True
        self._rilascio.clear()

    def rilascia(self) -> None:
        self._trattenuta = False
        self._rilascio.set()

    async def attendi(self, n: int, entro: float = 5.0) -> list[MessaggioRicevuto]:
        """Aspetta almeno `n` messaggi; fallisce se non arrivano entro `entro` secondi."""
        try:
            async with asyncio.timeout(entro):
                while len(self.messaggi) < n:
                    self._arrivato.clear()
                    await self._arrivato.wait()
        except TimeoutError:
            raise AssertionError(
                f"attesi {n} messaggi entro {entro} s, arrivati {len(self.messaggi)}"
            ) from None
        return list(self.messaggi)

    async def chiudi(self) -> None:
        self.rilascia()
        self.spegni()
        compiti = list(self._compiti)
        for compito in compiti:
            compito.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)

    async def _gestisci(
        self, lettore: asyncio.StreamReader, scrittore: asyncio.StreamWriter
    ) -> None:
        compito = asyncio.current_task()
        if compito is not None:
            self._compiti.add(compito)
        self._connessioni.add(scrittore)
        try:
            if self._trattenuta:
                await self._rilascio.wait()
            if "CONNESSIONE" in self._errori:
                await _invia(scrittore, self._errori["CONNESSIONE"])
                return
            await _invia(scrittore, "220 promptshield.test ESMTP di prova")
            await self._sessione(lettore, scrittore)
        except ConnectionError:
            return
        finally:
            self._connessioni.discard(scrittore)
            if compito is not None:
                self._compiti.discard(compito)
            scrittore.close()

    async def _sessione(
        self, lettore: asyncio.StreamReader, scrittore: asyncio.StreamWriter
    ) -> None:
        saluto = False
        mittente: str | None = None
        destinatari: list[str] = []
        while True:
            riga = await lettore.readline()
            if not riga:
                return
            comando, _, argomento = riga.decode("utf-8", "replace").rstrip("\r\n").partition(" ")
            comando = comando.upper()
            if comando in self._errori:
                await _invia(scrittore, self._errori[comando])
            elif comando in ("EHLO", "HELO"):
                saluto = True
                mittente = None
                destinatari = []
                if comando == "EHLO":
                    await _invia(scrittore, "250-promptshield.test")
                    await _invia(scrittore, "250 8BITMIME")
                else:
                    await _invia(scrittore, "250 promptshield.test")
            elif comando == "NOOP":
                await _invia(scrittore, "250 2.0.0 OK")
            elif comando == "RSET":
                mittente = None
                destinatari = []
                await _invia(scrittore, "250 2.0.0 Transazione annullata")
            elif comando == "QUIT":
                await _invia(scrittore, "221 2.0.0 Arrivederci")
                return
            elif comando == "MAIL":
                indirizzo = _parametro(argomento, "FROM")
                if not saluto:
                    await _invia(scrittore, "503 5.5.1 Serve prima EHLO o HELO")
                elif mittente is not None:
                    await _invia(scrittore, "503 5.5.1 C'è già una transazione: usa RSET")
                elif indirizzo is None:
                    await _invia(scrittore, "501 5.5.4 Sintassi: MAIL FROM:<indirizzo>")
                else:
                    mittente = indirizzo
                    await _invia(scrittore, "250 2.1.0 Mittente accettato")
            elif comando == "RCPT":
                indirizzo = _parametro(argomento, "TO")
                if mittente is None:
                    await _invia(scrittore, "503 5.5.1 Serve prima MAIL FROM")
                elif indirizzo is None:
                    await _invia(scrittore, "501 5.5.4 Sintassi: RCPT TO:<indirizzo>")
                else:
                    destinatari.append(indirizzo)
                    await _invia(scrittore, "250 2.1.5 Destinatario accettato")
            elif comando == "DATA":
                if mittente is None or not destinatari:
                    await _invia(scrittore, "503 5.5.1 Serve prima RCPT TO")
                else:
                    await _invia(scrittore, "354 Termina il messaggio con un punto da solo")
                    dati = await _leggi_dati(lettore)
                    self.messaggi.append(
                        MessaggioRicevuto(
                            mittente,
                            tuple(destinatari),
                            message_from_bytes(dati, policy=policy.default),
                        )
                    )
                    self._arrivato.set()
                    mittente = None
                    destinatari = []
                    await _invia(scrittore, "250 2.0.0 Messaggio accettato")
            else:
                await _invia(scrittore, "500 5.5.1 Comando non riconosciuto")


def _parametro(argomento: str, chiave: str) -> str | None:
    """`FROM:<a@b>` diventa `a@b`, senza spazi né parametri; None se la chiave è altra."""
    nome, _, valore = argomento.partition(":")
    if nome.strip().upper() != chiave:
        return None
    return valore.strip().split(">")[0].lstrip("<").strip()


async def _leggi_dati(lettore: asyncio.StreamReader) -> bytes:
    """Legge fino alla riga con il solo punto; un punto iniziale raddoppiato torna singolo."""
    righe: list[bytes] = []
    while True:
        riga = await lettore.readline()
        if not riga:
            raise ConnectionResetError("connessione chiusa durante DATA")
        if riga.rstrip(b"\r\n") == b".":
            return b"".join(righe)
        if riga.startswith(b".."):
            riga = riga[1:]
        righe.append(riga)


async def _invia(scrittore: asyncio.StreamWriter, riga: str) -> None:
    scrittore.write(riga.encode("utf-8") + b"\r\n")
    await scrittore.drain()


@asynccontextmanager
async def avvia_posta() -> AsyncIterator[PostaFinta]:
    posta = PostaFinta()
    await posta.avvia()
    try:
        yield posta
    finally:
        await posta.chiudi()
