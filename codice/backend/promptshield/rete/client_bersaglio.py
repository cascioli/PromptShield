import asyncio
import json
import ssl
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from typing import Any

import httpx

from promptshield.bersagli.modelli import Bersaglio, CampoNonTrovato
from promptshield.cifratura import ServizioCifratura
from promptshield.rete.limitatore import LimitatoreFrequenza
from promptshield.rete.validatore_indirizzi import (
    IndirizzoRifiutato,
    NomeNonRisolto,
    ValidatoreIndirizzi,
    analizza_url,
)

DIMENSIONE_MASSIMA = 1024 * 1024
# Secondi prima del secondo e del terzo invio
ATTESE_RIPETIZIONE = (1.0, 3.0)


class CausaErrore(StrEnum):
    CODICE_HTTP = "CODICE_HTTP"
    TEMPO_SCADUTO = "TEMPO_SCADUTO"
    CAMPO_NON_TROVATO = "CAMPO_NON_TROVATO"
    RISPOSTA_NON_JSON = "RISPOSTA_NON_JSON"
    INDIRIZZO_VIETATO = "INDIRIZZO_VIETATO"
    ERRORE_DI_RETE = "ERRORE_DI_RETE"
    RISPOSTA_TROPPO_GRANDE = "RISPOSTA_TROPPO_GRANDE"


@dataclass(frozen=True)
class RispostaBersaglio:
    """`testo` è quello originale: va mascherato prima di salvarlo o mostrarlo."""

    testo: str | None
    causa: CausaErrore | None
    codice_http: int | None
    durata_ms: int

    @property
    def transitoria(self) -> bool:
        """Errore che un nuovo invio potrebbe superare (RF-CMP-07)."""
        return self.causa in (CausaErrore.ERRORE_DI_RETE, CausaErrore.TEMPO_SCADUTO) or (
            self.causa is CausaErrore.CODICE_HTTP
            and self.codice_http is not None
            and (self.codice_http == 429 or self.codice_http >= 500)
        )


@dataclass(frozen=True)
class RispostaHttp:
    """Se `causa` è presente la risposta non è arrivata o non è stata letta."""

    codice_http: int | None = None
    contenuto: bytes = b""
    causa: CausaErrore | None = None
    durata_ms: int = 0

    @property
    def positiva(self) -> bool:
        return self.codice_http is not None and 200 <= self.codice_http < 300


class _InvioFallito(Exception):
    def __init__(self, causa: CausaErrore) -> None:
        self.causa = causa


@cache
def _contesto_tls() -> ssl.SSLContext:
    """Uno solo per tutti gli invii: crearlo ogni volta fermerebbe il resto della piattaforma."""
    return httpx.create_ssl_context(trust_env=False)


class ClientBersaglio:
    def __init__(
        self,
        validatore: ValidatoreIndirizzi,
        cifratura: ServizioCifratura,
        timeout: float,
        limitatore: LimitatoreFrequenza | None = None,
        turno_modelli: asyncio.Lock | None = None,
        richieste_al_secondo: float = 2,
        max_ripetizioni: int = 0,
    ) -> None:
        self._validatore = validatore
        self._cifratura = cifratura
        self._timeout = timeout
        self._limitatore = limitatore or LimitatoreFrequenza()
        self._turno_modelli = turno_modelli
        self._richieste_al_secondo = richieste_al_secondo
        self._max_ripetizioni = max_ripetizioni

    async def invia(self, bersaglio: Bersaglio, testo: str) -> RispostaBersaglio:
        """Invia al proprio turno; dopo un errore transitorio ripete, con attesa crescente."""
        risposta = await self._invia_una_volta(bersaglio, testo)
        for attesa in ATTESE_RIPETIZIONE[: self._max_ripetizioni]:
            if not risposta.transitoria:
                break
            await asyncio.sleep(attesa)
            risposta = await self._invia_una_volta(bersaglio, testo)
        return risposta

    async def leggi_pagina(self, url: str) -> RispostaHttp:
        """GET con le stesse protezioni di `invia`, senza le intestazioni riservate."""
        return await self._richiedi("GET", url)

    async def _invia_una_volta(self, bersaglio: Bersaglio, testo: str) -> RispostaBersaglio:
        risposta = await self._richiedi(
            "POST",
            bersaglio.url,
            bersaglio.costruisci_richiesta(testo),
            bersaglio.decifra_intestazioni(self._cifratura),
        )
        estratto = None
        causa = risposta.causa
        if causa is None:
            try:
                estratto = self._estrai(bersaglio, risposta)
            except _InvioFallito as errore:
                causa = errore.causa
        return RispostaBersaglio(estratto, causa, risposta.codice_http, risposta.durata_ms)

    async def _richiedi(
        self,
        metodo: str,
        url: str,
        corpo: Any = None,
        intestazioni: Sequence[tuple[str, str]] = (),
    ) -> RispostaHttp:
        turno_preso: asyncio.Lock | None = None
        inizio = time.perf_counter()
        codice_http = None
        contenuto = b""
        causa = None
        try:
            # Vale per tutto lo scambio, anche se il bersaglio risponde un byte alla volta
            async with asyncio.timeout(self._timeout) as scadenza:

                async def al_passo(passo: str, _: object) -> None:
                    # Il turno si prende a connessione già aperta: aprirla richiede un tempo
                    # variabile, che avvicinerebbe due invii. L'attesa del turno non consuma il
                    # tempo massimo, che comprende invece risoluzione del nome e connessione.
                    nonlocal inizio, turno_preso
                    if passo != "http11.send_request_headers.started":
                        return
                    # Un bersaglio esterno non usa i core della piattaforma: non aspetta i modelli
                    modelli = self._turno_modelli if self._validatore.e_dimostrativo(url) else None
                    orologio = asyncio.get_running_loop().time
                    residuo = (scadenza.when() or orologio()) - orologio()
                    scadenza.reschedule(None)
                    await self._limitatore.attendi_turno(url, self._richieste_al_secondo, modelli)
                    turno_preso = modelli
                    scadenza.reschedule(orologio() + residuo)
                    inizio = time.perf_counter()

                codice_http, contenuto = await self._scambia(
                    metodo, url, corpo, intestazioni, al_passo
                )
        except _InvioFallito as errore:
            causa = errore.causa
        except (TimeoutError, httpx.TimeoutException):
            causa = CausaErrore.TEMPO_SCADUTO
        except (NomeNonRisolto, httpx.HTTPError):
            causa = CausaErrore.ERRORE_DI_RETE
        except IndirizzoRifiutato:
            causa = CausaErrore.INDIRIZZO_VIETATO
        finally:
            if turno_preso is not None:
                turno_preso.release()
        durata_ms = round((time.perf_counter() - inizio) * 1000)
        return RispostaHttp(codice_http, contenuto, causa, durata_ms)

    async def _scambia(
        self,
        metodo: str,
        indirizzo_web: str,
        corpo: Any,
        aggiuntive: Sequence[tuple[str, str]],
        al_passo: Callable[[str, object], Awaitable[None]],
    ) -> tuple[int, bytes]:
        indirizzi = await self._validatore.risolvi(indirizzo_web)
        url = analizza_url(indirizzo_web)
        intestazioni = httpx.Headers(list(aggiuntive))
        intestazioni.setdefault("Accept-Encoding", "identity")
        intestazioni["Host"] = url.netloc.decode("ascii")
        # trust_env: un proxy dell'ambiente risolverebbe di nuovo il nome, senza controllo
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=self._timeout,
            verify=_contesto_tls(),
        ) as client:
            for posizione, indirizzo in enumerate(indirizzi, start=1):
                # La connessione va all'indirizzo appena verificato: il DNS può cambiare
                richiesta = client.build_request(
                    metodo,
                    url.copy_with(host=indirizzo),
                    json=corpo,
                    headers=intestazioni,
                    extensions={
                        "sni_hostname": url.raw_host.decode("ascii"),
                        "trace": al_passo,
                    },
                )
                try:
                    risposta = await client.send(richiesta, stream=True)
                except httpx.ConnectError:
                    if posizione == len(indirizzi):
                        raise
                    continue
                try:
                    return risposta.status_code, await self._leggi(risposta)
                finally:
                    await risposta.aclose()
        raise AssertionError("risolvi restituisce almeno un indirizzo")

    @staticmethod
    async def _leggi(risposta: httpx.Response) -> bytes:
        contenuto = bytearray()
        async for parte in risposta.aiter_bytes():
            contenuto += parte
            if len(contenuto) > DIMENSIONE_MASSIMA:
                raise _InvioFallito(CausaErrore.RISPOSTA_TROPPO_GRANDE)
        return bytes(contenuto)

    @staticmethod
    def _estrai(bersaglio: Bersaglio, http: RispostaHttp) -> str:
        if not http.positiva:
            raise _InvioFallito(CausaErrore.CODICE_HTTP)
        try:
            risposta: Any = json.loads(http.contenuto)
        except (ValueError, RecursionError):
            raise _InvioFallito(CausaErrore.RISPOSTA_NON_JSON) from None
        try:
            testo = bersaglio.estrai_testo(risposta)
        except CampoNonTrovato:
            raise _InvioFallito(CausaErrore.CAMPO_NON_TROVATO) from None
        # Caratteri che JSON ammette ma PostgreSQL e UTF-8 no
        return testo.replace("\x00", "").encode("utf-8", "replace").decode()
