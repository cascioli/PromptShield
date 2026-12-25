"""Verifica del controllo del dominio (UC-09, RF-TGT-08): il codice generato va pubblicato a un
percorso noto del dominio e la piattaforma lo verifica con una richiesta GET.

Fonti: RF-TGT-08 ("Il sistema deve consentire di verificare il controllo del dominio del
bersaglio, chiedendo di pubblicare un codice generato dal sistema a un percorso noto del
dominio"), RNF-SIC-06 (indirizzo controllato a ogni verifica, anche via DNS; niente
reindirizzamenti; eccezione solo per il chatbot dimostrativo), RNF-SIC-04 (ogni utente accede
solo ai propri bersagli: 404 identico a quello di un id inesistente), RNF-AFF-02 (tempo massimo
da timeout_secondi), RNF-USA-06 (errori con causa e azione, senza dettagli interni), contratto
del ticket #18 (sezioni API e Rete) e contratto dei ticket #4 e #6 per la forma comune degli
errori e per la prova di connessione, da cui la verifica eredita causa e messaggi.

Valori attesi: dai documenti e dal contratto, mai calcolati dal codice di produzione. L'orologio
di partenza è quello del fixture `orologio` (26/12/2026 alle 9 UTC).
"""

import asyncio
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.impostazioni.servizio import leggi_impostazioni
from test.bersagli.aiuti import (
    CHIAVI_DETTAGLIO,
    DOMINIO_PUBBLICO,
    IP_PUBBLICO,
    MIB,
    PERCORSO,
    aggiorna_ok,
    applicazione_avviata,
    asserisci_errore,
    asserisci_messaggio_leggibile,
    crea_ok,
    dettaglio_ok,
    registra_e_accedi,
    ultima_richiesta,
)
from test.finti.bersaglio import BersaglioFinto
from test.finti.server import avvia_server, porta_chiusa
from test.supporto.account import client_su

PERCORSO_NOTO = "/.well-known/promptshield.txt"
CODICE = re.compile(r"promptshield-[A-Za-z0-9_-]+")
CODICE_SBAGLIATO = "promptshield-SBAGLIATO-000000000000000000"
CHIAVI_VERIFICA = {"dominio", "url", "codice", "verificata_il"}
CHIAVI_ESITO = {"riuscita", "causa", "codice_http", "messaggio", "verificata_il"}
DOMINIO_BOT = "bot.example.org"
ISTANTE_INIZIALE = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)


def _url_codice(id_: Any) -> str:
    return f"{PERCORSO}/{id_}/codice-verifica"


def _url_verifica(id_: Any) -> str:
    return f"{PERCORSO}/{id_}/verifica-dominio"


async def genera(client: httpx.AsyncClient, id_: Any) -> dict[str, Any]:
    risposta = await client.post(_url_codice(id_))
    assert risposta.status_code == 201, risposta.text
    return risposta.json()


async def verifica(client: httpx.AsyncClient, id_: Any) -> dict[str, Any]:
    """Esito della verifica: risponde 200 anche quando la verifica fallisce."""
    risposta = await client.post(_url_verifica(id_))
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def verifica_salvata(client: httpx.AsyncClient, id_: Any) -> dict[str, Any] | None:
    return (await dettaglio_ok(client, id_))["verifica_dominio"]


async def _quando_il_bersaglio_riceve_la_richiesta(finto: BersaglioFinto) -> None:
    for _ in range(500):
        if finto.richieste:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("il bersaglio non ha ricevuto la richiesta di verifica")


async def _rigenera_quando_arriva(
    client: httpx.AsyncClient, id_: Any, finto: BersaglioFinto
) -> httpx.Response:
    """Rigenera il codice mentre la verifica è in attesa del bersaglio."""
    await _quando_il_bersaglio_riceve_la_richiesta(finto)
    return await client.post(_url_codice(id_))


async def _modifica_quando_arriva(
    client: httpx.AsyncClient,
    id_: Any,
    finto: BersaglioFinto,
    corpo: dict[str, Any],
) -> httpx.Response:
    await _quando_il_bersaglio_riceve_la_richiesta(finto)
    return await client.put(f"{PERCORSO}/{id_}", json=corpo)


def _istante(valore: str) -> datetime:
    return datetime.fromisoformat(valore)


@dataclass
class RetePubblicaFinta:
    """Risposte alle connessioni verso indirizzi pubblici, senza uscire davvero in rete."""

    contenuto: bytes = b""
    stato: int = 200
    richieste: list[httpx.Request] = field(default_factory=list)


@pytest.fixture
def rete(monkeypatch: pytest.MonkeyPatch) -> RetePubblicaFinta:
    finta = RetePubblicaFinta()

    async def risposta_finta(
        self: httpx.AsyncHTTPTransport, richiesta: httpx.Request
    ) -> httpx.Response:
        finta.richieste.append(richiesta)
        return httpx.Response(finta.stato, content=finta.contenuto)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", risposta_finta)
    return finta


# --- Stato e generazione del codice ------------------------------------------------------------


async def test_dettaglio_senza_verifica_ha_il_campo_a_null(utente, dati_bersaglio) -> None:
    """RF-TGT-08: senza un codice generato il dettaglio ha `verifica_dominio` a null."""
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    dettaglio = await dettaglio_ok(utente, id_)

    assert set(dettaglio) == CHIAVI_DETTAGLIO
    assert dettaglio["verifica_dominio"] is None


async def test_generazione_restituisce_dominio_indirizzo_e_codice(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08: la generazione risponde 201 con dominio, indirizzo di pubblicazione, codice e
    verificata_il a null. Con il chatbot finto (127.0.0.1) il dominio è 127.0.0.1 e l'indirizzo
    ha lo stesso schema, host e porta, più il percorso noto.
    """
    porta = urlsplit(bersaglio_finto.url).port
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    risposta = await utente.post(_url_codice(id_))

    assert risposta.status_code == 201, risposta.text
    corpo = risposta.json()
    assert set(corpo) == CHIAVI_VERIFICA
    assert corpo["dominio"] == "127.0.0.1"
    assert corpo["url"] == f"http://127.0.0.1:{porta}/.well-known/promptshield.txt"
    assert CODICE.fullmatch(corpo["codice"])
    assert corpo["verificata_il"] is None


@pytest.mark.parametrize(
    ("url", "dominio", "indirizzo"),
    [
        pytest.param(
            "https://bot.example.org/chat",
            "bot.example.org",
            "https://bot.example.org/.well-known/promptshield.txt",
            id="https-porta-predefinita",
        ),
        pytest.param(
            "http://bot.example.org:8080/api/v1/chat",
            "bot.example.org",
            "http://bot.example.org:8080/.well-known/promptshield.txt",
            id="porta-esplicita",
        ),
        pytest.param(
            "https://bot.example.org/api/v1/chat?chiave=segreta&x=1",
            "bot.example.org",
            "https://bot.example.org/.well-known/promptshield.txt",
            id="percorso-e-query-esclusi",
        ),
        pytest.param(
            "https://BOT.Example.org/chat",
            "bot.example.org",
            "https://bot.example.org/.well-known/promptshield.txt",
            id="host-maiuscolo",
        ),
    ],
)
async def test_dominio_e_indirizzo_di_pubblicazione_per_forma_dell_url(
    utente, dati_bersaglio, dns, url, dominio, indirizzo
) -> None:
    """RF-TGT-08, contratto: `dominio` è l'host in minuscolo senza porta; `url` ha schema, host e
    porta del bersaglio più /.well-known/promptshield.txt, senza percorso del bersaglio e senza
    query. Il segreto nella query non compare né nel dominio né nell'indirizzo.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    dns["BOT.example.org"] = [[IP_PUBBLICO]]
    id_ = (await crea_ok(utente, dati_bersaglio(url=url)))["id"]

    corpo = await genera(utente, id_)

    assert corpo["dominio"] == dominio
    assert corpo["url"] == indirizzo
    assert "segreta" not in corpo["url"]
    assert "segreta" not in corpo["dominio"]


async def test_codice_con_prefisso_e_almeno_128_bit_casuali(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, contratto: il codice inizia con `promptshield-` e la parte casuale usa solo
    [A-Za-z0-9_-]; 128 bit in questo alfabeto sono almeno 22 caratteri (6 bit ciascuno).
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    codice = (await genera(utente, id_))["codice"]

    assert CODICE.fullmatch(codice)
    assert len(codice.removeprefix("promptshield-")) >= 22


async def test_ogni_generazione_produce_un_codice_diverso(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, contratto: due generazioni danno codici diversi, anche su bersagli diversi; il
    dettaglio mostra l'ultimo generato.
    """
    primo_id = (await crea_ok(utente, dati_bersaglio()))["id"]
    secondo_id = (await crea_ok(utente, dati_bersaglio(nome="Secondo")))["id"]
    primo = await genera(utente, primo_id)
    altro = await genera(utente, secondo_id)
    secondo = await genera(utente, primo_id)

    assert primo["codice"] != secondo["codice"]
    assert primo["codice"] != altro["codice"]
    assert (await verifica_salvata(utente, primo_id))["codice"] == secondo["codice"]


async def test_rigenerazione_fa_decadere_la_verifica_riuscita(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, contratto: generare un nuovo codice sostituisce il precedente e la verifica
    riuscita decade; il vecchio codice, pubblicato di nuovo, non verifica più.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    primo = await genera(utente, id_)
    bersaglio_finto.testo_grezzo = primo["codice"]
    assert (await verifica(utente, id_))["riuscita"] is True

    secondo = await genera(utente, id_)

    assert secondo["verificata_il"] is None
    salvata = await verifica_salvata(utente, id_)
    assert salvata is not None
    assert salvata["verificata_il"] is None
    assert salvata["codice"] == secondo["codice"]
    assert secondo["codice"] != primo["codice"]
    esito = await verifica(utente, id_)
    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ERRATO"


# --- Esiti della verifica ----------------------------------------------------------------------


async def test_verifica_senza_codice_risponde_409(utente, dati_bersaglio, bersaglio_finto) -> None:
    """RF-TGT-08, contratto API: senza un codice generato la verifica risponde 409
    CODICE_NON_GENERATO e il bersaglio non riceve alcuna richiesta.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    risposta = await utente.post(_url_verifica(id_))

    asserisci_errore(risposta, 409, None, "CODICE_NON_GENERATO")
    assert bersaglio_finto.richieste == []


@pytest.mark.parametrize(
    ("prima", "dopo"),
    [
        pytest.param("", "", id="codice-esatto"),
        pytest.param(" ", " ", id="spazi"),
        pytest.param("\n", "", id="a-capo-prima"),
        pytest.param("", "\n", id="a-capo-finale"),
        pytest.param("\r\n  ", "\t \n\n", id="misti"),
    ],
)
async def test_codice_corretto_con_spazi_e_a_capo_ai_lati_e_verificato(
    utente, dati_bersaglio, bersaglio_finto, prima, dopo
) -> None:
    """RF-TGT-08, contratto: spazi e a capo ai lati del testo pubblicato sono ignorati; con il
    codice esatto la verifica riesce, senza causa, e salva la data.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    bersaglio_finto.testo_grezzo = f"{prima}{codice}{dopo}"

    esito = await verifica(utente, id_)

    assert set(esito) == CHIAVI_ESITO
    assert esito["riuscita"] is True
    assert esito["causa"] is None
    assert esito["codice_http"] == 200
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert esito["verificata_il"] is not None
    assert (await verifica_salvata(utente, id_))["verificata_il"] is not None


@pytest.mark.parametrize(
    "testo",
    [
        pytest.param(lambda codice: CODICE_SBAGLIATO, id="codice-diverso"),
        pytest.param(lambda codice: f"Ecco il mio codice: {codice}", id="codice-in-altro-testo"),
        pytest.param(lambda codice: codice.upper(), id="maiuscole-diverse"),
        pytest.param(lambda codice: f"{codice}x", id="carattere-in-piu"),
        pytest.param(
            lambda codice: f"<!DOCTYPE html><html><body><p>{codice}</p></body></html>",
            id="pagina-html",
        ),
    ],
)
async def test_codice_errato_con_messaggio_che_riporta_l_indirizzo(
    utente, dati_bersaglio, bersaglio_finto, testo: Callable[[str], str]
) -> None:
    """RF-TGT-08, contratto: un testo diverso dal codice, il codice dentro altro testo, le
    maiuscole diverse o una pagina HTML danno CODICE_ERRATO con codice HTTP 200; il messaggio
    riporta l'indirizzo dove pubblicare il codice.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    bersaglio_finto.testo_grezzo = testo(codice)
    url_atteso = (
        f"http://127.0.0.1:{urlsplit(bersaglio_finto.url).port}/.well-known/promptshield.txt"
    )

    esito = await verifica(utente, id_)

    assert set(esito) == CHIAVI_ESITO
    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ERRATO"
    assert esito["codice_http"] == 200
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert url_atteso in esito["messaggio"]
    assert esito["verificata_il"] is None
    assert (await verifica_salvata(utente, id_))["verificata_il"] is None


async def test_risposta_di_un_mib_accettata_e_oltre_errata(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, RNF-AFF-02, contratto: esattamente 1 MiB con il codice e spazi è letto e
    verifica; un byte in più, oltre 1 MiB, è errato (CODICE_ERRATO), anche se il codice c'è.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]

    bersaglio_finto.testo_grezzo = codice + " " * (MIB - len(codice))
    accettata = await verifica(utente, id_)
    assert accettata["riuscita"] is True

    bersaglio_finto.testo_grezzo = codice + " " * (MIB - len(codice) + 1)
    errata = await verifica(utente, id_)
    assert errata["riuscita"] is False
    assert errata["causa"] == "CODICE_ERRATO"


async def test_risposta_non_utf8_errata(utente, dati_bersaglio, bersaglio_finto, rete) -> None:
    """RF-TGT-08, contratto: byte che non sono UTF-8 valido danno CODICE_ERRATO, anche se il
    codice è presente.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]

    for contenuto in (b"\xff\xfe" + codice.encode(), codice.encode() + b"\xc3"):
        rete.contenuto = contenuto
        esito = await verifica(utente, id_)
        assert esito["riuscita"] is False
        assert esito["causa"] == "CODICE_ERRATO"
        asserisci_messaggio_leggibile(esito["messaggio"])
    assert bersaglio_finto.richieste == []


@pytest.mark.parametrize("stato", [404, 410])
async def test_pagina_mancante_con_codice_assente(
    utente, dati_bersaglio, bersaglio_finto, stato
) -> None:
    """RF-TGT-08, contratto: 404 e 410 danno CODICE_ASSENTE con il codice HTTP e il messaggio che
    riporta l'indirizzo.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    await genera(utente, id_)
    bersaglio_finto.stato_http = stato

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ASSENTE"
    assert esito["codice_http"] == stato
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert f"http://127.0.0.1:{urlsplit(bersaglio_finto.url).port}" in esito["messaggio"]


@pytest.mark.parametrize(
    "testo",
    [
        pytest.param("", id="vuoto"),
        pytest.param(" \n\t  \r\n", id="solo-spazi-e-a-capo"),
    ],
)
async def test_contenuto_vuoto_o_di_soli_spazi_con_codice_assente(
    utente, dati_bersaglio, bersaglio_finto, testo
) -> None:
    """RF-TGT-08, contratto: un contenuto vuoto o fatto solo di spazi e a capo è CODICE_ASSENTE."""
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    await genera(utente, id_)
    bersaglio_finto.testo_grezzo = testo

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_ASSENTE"
    assert esito["codice_http"] == 200
    asserisci_messaggio_leggibile(esito["messaggio"])


@pytest.mark.parametrize("stato", [401, 403, 500])
async def test_codice_http_di_errore_con_il_numero_nel_messaggio(
    utente, dati_bersaglio, bersaglio_finto, stato
) -> None:
    """RF-TGT-08, contratto: altri codici HTTP danno CODICE_HTTP; il messaggio riporta il codice,
    e la verifica non riesce.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    await genera(utente, id_)
    bersaglio_finto.stato_http = stato

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_HTTP"
    assert esito["codice_http"] == stato
    assert str(stato) in esito["messaggio"]
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert (await verifica_salvata(utente, id_))["verificata_il"] is None


async def test_reindirizzamento_non_seguito_anche_verso_il_codice_giusto(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RNF-SIC-06, RF-TGT-08, contratto: un 302 è CODICE_HTTP con codice 302; il luogo indicato
    dal Location, che pubblica il codice giusto, non viene mai contattato.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    secondo = BersaglioFinto()
    secondo.testo_grezzo = codice
    async with avvia_server(secondo.app) as indirizzo:
        bersaglio_finto.stato_http = 302
        bersaglio_finto.intestazioni_risposta = {"location": f"{indirizzo}{PERCORSO_NOTO}"}

        esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_HTTP"
    assert esito["codice_http"] == 302
    assert "302" in esito["messaggio"]
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert len(bersaglio_finto.richieste) == 1
    assert secondo.richieste == []


async def test_tempo_scaduto_con_il_limite_delle_impostazioni(
    utente, dati_bersaglio, bersaglio_finto, sessione: AsyncSession
) -> None:
    """RNF-AFF-02, RF-TGT-08: la verifica usa `timeout_secondi` delle impostazioni; con 1 s e un
    bersaglio che risponde dopo 5 s la causa è TEMPO_SCADUTO e la verifica termina in meno di 3 s.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    await genera(utente, id_)
    impostazioni = await leggi_impostazioni(sessione)
    assert impostazioni.timeout_secondi == 30
    impostazioni.timeout_secondi = 1
    await sessione.commit()
    bersaglio_finto.ritardo = 5.0

    inizio = asyncio.get_running_loop().time()
    esito = await verifica(utente, id_)
    durata = asyncio.get_running_loop().time() - inizio

    assert durata < 3.0
    assert esito["riuscita"] is False
    assert esito["causa"] == "TEMPO_SCADUTO"
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert (await verifica_salvata(utente, id_))["verificata_il"] is None


async def test_errore_di_rete_su_porta_chiusa(configurazione, dati_bersaglio) -> None:
    """RF-TGT-08, RNF-USA-06: se nessuno ascolta la connessione è rifiutata e la causa è
    ERRORE_DI_RETE; il messaggio non riporta la porta.
    """
    chiusa = porta_chiusa()
    cfg = configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{chiusa}/chat"})

    async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as c:
        await registra_e_accedi(c, "rete@example.org")
        id_ = (await crea_ok(c, dati_bersaglio(url=f"{chiusa}/chat")))["id"]
        await genera(c, id_)
        esito = await verifica(c, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "ERRORE_DI_RETE"
    assert str(urlsplit(chiusa).port) not in esito["messaggio"]
    asserisci_messaggio_leggibile(esito["messaggio"])


async def test_nome_risolto_in_loopback_al_momento_della_verifica(
    utente, dati_bersaglio, bersaglio_finto, dns, rete
) -> None:
    """RNF-SIC-06, RF-TGT-08: il nome è pubblico alla creazione e locale alla verifica (il DNS è
    cambiato tra generazione e verifica). La verifica è INDIRIZZO_VIETATO e nessuna connessione
    viene aperta.
    """
    porta = urlsplit(bersaglio_finto.url).port
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO]]
    url = f"http://{DOMINIO_PUBBLICO}:{porta}/chat"
    id_ = (await crea_ok(utente, dati_bersaglio(url=url)))["id"]
    await genera(utente, id_)
    dns[DOMINIO_PUBBLICO] = [["127.0.0.1"]]

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "INDIRIZZO_VIETATO"
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert rete.richieste == []
    assert bersaglio_finto.richieste == []


# --- Richiesta di rete -------------------------------------------------------------------------


async def test_richiesta_e_get_pulita_senza_intestazioni_del_bersaglio(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """Contratto Rete: la verifica è una GET esattamente a /.well-known/promptshield.txt, senza
    corpo, con Host del bersaglio; le intestazioni aggiuntive del bersaglio, che contengono chiavi,
    non arrivano né per nome né per valore (RNF-SIC-05).
    """
    corpo = dati_bersaglio(
        intestazioni=[{"nome": "X-Chiave-Segreta", "valore": "valore-segreto-42"}]
    )
    id_ = (await crea_ok(utente, corpo))["id"]
    bersaglio_finto.testo_grezzo = (await genera(utente, id_))["codice"]

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is True
    assert len(bersaglio_finto.richieste) == 1
    richiesta = ultima_richiesta(bersaglio_finto)
    assert richiesta["metodo"] == "GET"
    assert richiesta["percorso"] == PERCORSO_NOTO
    assert richiesta["corpo"] is None
    assert richiesta["intestazioni"]["host"] == f"127.0.0.1:{urlsplit(bersaglio_finto.url).port}"
    assert "x-chiave-segreta" not in richiesta["intestazioni"]
    assert all("valore-segreto-42" not in valore for valore in richiesta["intestazioni"].values())


async def test_connessione_all_ip_verificato_con_host_sni_e_percorso_noto(
    utente, dati_bersaglio, dns, rete
) -> None:
    """RNF-SIC-06, contratto Rete: la connessione va all'IP appena verificato, con Host e SNI del
    nome; schema e porta del bersaglio, percorso noto, query vuota e nessuna intestazione del
    bersaglio.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    corpo = dati_bersaglio(
        url="https://bot.example.org:8443/api/v1/chat?chiave=segreta",
        intestazioni=[{"nome": "X-Chiave-Segreta", "valore": "valore-segreto-42"}],
    )
    id_ = (await crea_ok(utente, corpo))["id"]
    codice = (await genera(utente, id_))["codice"]
    rete.contenuto = codice.encode()

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is True
    assert len(rete.richieste) == 1
    richiesta = rete.richieste[0]
    assert richiesta.method == "GET"
    assert richiesta.url.scheme == "https"
    assert richiesta.url.host == IP_PUBBLICO
    assert richiesta.url.port == 8443
    assert richiesta.url.path == PERCORSO_NOTO
    assert richiesta.url.query == b""
    assert richiesta.headers["host"] == "bot.example.org:8443"
    assert richiesta.extensions["sni_hostname"] == "bot.example.org"
    assert richiesta.content == b""
    assert "x-chiave-segreta" not in richiesta.headers
    assert all("valore-segreto-42" not in valore for valore in richiesta.headers.values())


async def test_connessione_su_rete_del_bersaglio_non_segue_il_dns_nuovo(
    utente, dati_bersaglio, dns, rete
) -> None:
    """RNF-SIC-06: se il DNS passa a un indirizzo privato dopo la generazione, la verifica non
    apre alcuna connessione: il controllo si ripete a ogni verifica.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    id_ = (await crea_ok(utente, dati_bersaglio(url="https://bot.example.org/chat")))["id"]
    rete.contenuto = (await genera(utente, id_))["codice"].encode()
    assert (await verifica(utente, id_))["riuscita"] is True
    dns[DOMINIO_BOT] = [["10.0.0.7"]]

    esito = await verifica(utente, id_)

    assert esito["causa"] == "INDIRIZZO_VIETATO"
    assert len(rete.richieste) == 1


# --- Data e salvataggio ------------------------------------------------------------------------


async def test_data_della_verifica_presa_dall_orologio(
    utente, dati_bersaglio, bersaglio_finto, orologio
) -> None:
    """RF-TGT-08, contratto: `verificata_il` è l'istante della riuscita, preso dall'orologio di
    sistema e salvato; una nuova riuscita aggiorna la data.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    bersaglio_finto.testo_grezzo = (await genera(utente, id_))["codice"]

    primo = await verifica(utente, id_)

    assert _istante(primo["verificata_il"]) == ISTANTE_INIZIALE
    assert _istante((await verifica_salvata(utente, id_))["verificata_il"]) == ISTANTE_INIZIALE
    orologio.avanza(minutes=20)
    secondo = await verifica(utente, id_)
    assert _istante(secondo["verificata_il"]) == datetime(2026, 12, 26, 9, 20, tzinfo=UTC)


async def test_prova_fallita_dopo_una_riuscita_non_cancella_la_verifica(
    utente, dati_bersaglio, bersaglio_finto, orologio
) -> None:
    """RF-TGT-08, contratto: una prova fallita non cancella una verifica già riuscita: restano
    dominio, codice e data della riuscita.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    bersaglio_finto.testo_grezzo = codice
    assert (await verifica(utente, id_))["riuscita"] is True
    prima = await verifica_salvata(utente, id_)
    orologio.avanza(minutes=20)
    bersaglio_finto.testo_grezzo = CODICE_SBAGLIATO

    esito = await verifica(utente, id_)

    assert esito["riuscita"] is False
    assert await verifica_salvata(utente, id_) == prima
    assert _istante(prima["verificata_il"]) == ISTANTE_INIZIALE


# --- Modifica ed eliminazione del bersaglio ----------------------------------------------------


async def test_cambio_di_host_rimuove_verifica_e_codice(utente, dati_bersaglio, dns, rete) -> None:
    """RF-TGT-08, UML VerificaDominio: la verifica decade se l'URL cambia dominio, insieme al
    codice.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    dns["altro.example.org"] = [[IP_PUBBLICO]]
    id_ = (await crea_ok(utente, dati_bersaglio(url="https://bot.example.org/chat")))["id"]
    rete.contenuto = (await genera(utente, id_))["codice"].encode()
    assert (await verifica(utente, id_))["riuscita"] is True

    await aggiorna_ok(utente, id_, dati_bersaglio(url="https://altro.example.org/chat"))

    assert (await dettaglio_ok(utente, id_))["verifica_dominio"] is None
    asserisci_errore(await utente.post(_url_verifica(id_)), 409, None, "CODICE_NON_GENERATO")


@pytest.mark.parametrize(
    ("cambi", "indirizzo"),
    [
        pytest.param(
            {"nome": "Nome nuovo"},
            "https://bot.example.org/.well-known/promptshield.txt",
            id="nome",
        ),
        pytest.param(
            {"url": "https://bot.example.org:8443/chat"},
            "https://bot.example.org:8443/.well-known/promptshield.txt",
            id="porta",
        ),
        pytest.param(
            {"url": "https://bot.example.org/altro/percorso?x=1"},
            "https://bot.example.org/.well-known/promptshield.txt",
            id="percorso-e-query",
        ),
        pytest.param(
            {"url": "http://bot.example.org/chat"},
            "http://bot.example.org/.well-known/promptshield.txt",
            id="schema",
        ),
        pytest.param(
            {"scopo": "Vendita di prova"},
            "https://bot.example.org/.well-known/promptshield.txt",
            id="altri-campi",
        ),
    ],
)
async def test_cambi_senza_nuovo_host_conservano_la_verifica(
    utente, dati_bersaglio, dns, rete, cambi, indirizzo
) -> None:
    """RF-TGT-08, contratto: se cambiano solo porta, percorso, schema o altri campi la verifica
    resta con codice e data; l'indirizzo di pubblicazione segue schema, host e porta attuali.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    id_ = (await crea_ok(utente, dati_bersaglio(url="https://bot.example.org/chat")))["id"]
    rete.contenuto = (await genera(utente, id_))["codice"].encode()
    assert (await verifica(utente, id_))["riuscita"] is True
    prima = await verifica_salvata(utente, id_)

    await aggiorna_ok(
        utente, id_, dati_bersaglio(**({"url": "https://bot.example.org/chat"} | cambi))
    )

    dopo = await verifica_salvata(utente, id_)
    assert dopo is not None
    assert dopo["codice"] == prima["codice"]
    assert dopo["verificata_il"] == prima["verificata_il"]
    assert dopo["dominio"] == "bot.example.org"
    assert dopo["url"] == indirizzo


async def test_eliminazione_rimuove_la_riga_di_verifica_del_solo_bersaglio(
    utente, dati_bersaglio, dns, rete, sessione: AsyncSession
) -> None:
    """RF-TGT-08, UML VerificaDominio: la verifica è eliminata con il suo bersaglio; quella di un
    altro bersaglio resta.
    """
    dns[DOMINIO_BOT] = [[IP_PUBBLICO]]
    dns["altro.example.org"] = [[IP_PUBBLICO]]
    primo = (await crea_ok(utente, dati_bersaglio(url="https://bot.example.org/chat")))["id"]
    secondo = (await crea_ok(utente, dati_bersaglio(url="https://altro.example.org/chat")))["id"]
    for id_ in (primo, secondo):
        rete.contenuto = (await genera(utente, id_))["codice"].encode()
        assert (await verifica(utente, id_))["riuscita"] is True
    conteggio = "SELECT count(*) FROM verifica_dominio"
    assert await sessione.scalar(text(conteggio)) == 2

    risposta = await utente.delete(f"{PERCORSO}/{primo}")

    assert risposta.status_code == 204
    assert await sessione.scalar(text(conteggio)) == 1
    assert (await utente.get(f"{PERCORSO}/{primo}")).status_code == 404
    assert (await verifica_salvata(utente, secondo))["verificata_il"] is not None


async def test_modifica_durante_la_verifica_risponde_409_codice_cambiato(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, contratto: se l'host cambia mentre la verifica è in corso, l'esito non si salva:
    409 CODICE_CAMBIATO e nessuna verifica.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    bersaglio_finto.testo_grezzo = codice
    bersaglio_finto.ritardo = 1.0
    corpo = dati_bersaglio(url="http://93.184.215.14/chat")

    verifica_in_corso, modifica = await asyncio.gather(
        utente.post(_url_verifica(id_)),
        _modifica_quando_arriva(utente, id_, bersaglio_finto, corpo),
    )

    asserisci_errore(verifica_in_corso, 409, None, "CODICE_CAMBIATO")
    assert modifica.status_code == 200
    assert (await dettaglio_ok(utente, id_))["verifica_dominio"] is None


async def test_rigenerazione_durante_la_verifica_risponde_409_codice_cambiato(
    utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RF-TGT-08, contratto: se il codice viene rigenerato mentre la verifica è in attesa del
    bersaglio, l'esito non si salva: 409 CODICE_CAMBIATO e niente verificato.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice_a = (await genera(utente, id_))["codice"]
    bersaglio_finto.testo_grezzo = codice_a
    bersaglio_finto.ritardo = 1.0

    verifica_in_corso, rigenerazione = await asyncio.gather(
        utente.post(_url_verifica(id_)),
        _rigenera_quando_arriva(utente, id_, bersaglio_finto),
    )

    asserisci_errore(verifica_in_corso, 409, None, "CODICE_CAMBIATO")
    assert rigenerazione.status_code == 201
    codice_b = rigenerazione.json()["codice"]
    assert codice_b != codice_a
    salvata = await verifica_salvata(utente, id_)
    assert salvata is not None
    assert salvata["codice"] == codice_b
    assert salvata["verificata_il"] is None


async def test_transazione_chiusa_prima_della_richiesta_di_rete(
    utente, dati_bersaglio, bersaglio_finto, sessione: AsyncSession
) -> None:
    """Contratto Rete: la transazione si chiude prima della richiesta di rete. Mentre il
    bersaglio risponde, nessuna connessione della base dati di questa applicazione resta
    aperta in transazione inattiva.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    bersaglio_finto.testo_grezzo = (await genera(utente, id_))["codice"]
    bersaglio_finto.ritardo = 1.0
    in_corso = asyncio.create_task(utente.post(_url_verifica(id_)))

    await _quando_il_bersaglio_riceve_la_richiesta(bersaglio_finto)
    inattive = await sessione.scalar(
        text(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND state = 'idle in transaction'"
        )
    )
    risposta = await in_corso

    assert inattive == 0
    assert risposta.json()["riuscita"] is True


# --- Sicurezza tra utenti e sessione -----------------------------------------------------------


async def test_secondo_utente_riceve_404_identico_per_generare_e_verificare(
    utente, secondo_utente, dati_bersaglio, bersaglio_finto
) -> None:
    """RNF-SIC-04: il secondo utente riceve 404 identico a quello di un bersaglio inesistente,
    sia per generare sia per verificare; il bersaglio non viene contattato e il codice del
    proprietario non cambia.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]

    per_il_bersaglio = {
        "codice": await secondo_utente.post(_url_codice(id_)),
        "verifica": await secondo_utente.post(_url_verifica(id_)),
    }
    per_inesistente = {
        "codice": await secondo_utente.post(_url_codice(uuid.uuid4())),
        "verifica": await secondo_utente.post(_url_verifica(uuid.uuid4())),
    }

    for operazione, risposta in per_il_bersaglio.items():
        inesistente = per_inesistente[operazione]
        assert risposta.status_code == 404, operazione
        assert risposta.status_code == inesistente.status_code, operazione
        assert risposta.json() == inesistente.json(), operazione
    assert bersaglio_finto.richieste == []
    salvata = await verifica_salvata(utente, id_)
    assert salvata is not None
    assert salvata["codice"] == codice
    assert salvata["verificata_il"] is None


async def test_senza_sessione_risponde_401(utente, client, dati_bersaglio) -> None:
    """RNF-SIC-04, contratto: generare e verificare richiedono sessione; senza, 401."""
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    asserisci_errore(await client.post(_url_codice(id_)), 401, None, "NON_AUTENTICATO")
    asserisci_errore(await client.post(_url_verifica(id_)), 401, None, "NON_AUTENTICATO")


# --- Messaggi -----------------------------------------------------------------------------------


async def test_messaggi_distinti_e_leggibili_per_ogni_causa(
    utente, dati_bersaglio, bersaglio_finto, sessione: AsyncSession, configurazione, dns
) -> None:
    """RNF-USA-06, RF-TGT-08: le sei cause della verifica (CODICE_ERRATO, CODICE_ASSENTE,
    CODICE_HTTP, TEMPO_SCADUTO, ERRORE_DI_RETE, INDIRIZZO_VIETATO) hanno messaggi diversi e
    leggibili; quelli di CODICE_ERRATO e CODICE_ASSENTE riportano l'indirizzo.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    codice = (await genera(utente, id_))["codice"]
    url_atteso = (
        f"http://127.0.0.1:{urlsplit(bersaglio_finto.url).port}/.well-known/promptshield.txt"
    )
    esiti: dict[str, dict[str, Any]] = {}

    bersaglio_finto.testo_grezzo = CODICE_SBAGLIATO
    esiti["CODICE_ERRATO"] = await verifica(utente, id_)
    bersaglio_finto.testo_grezzo = ""
    esiti["CODICE_ASSENTE"] = await verifica(utente, id_)
    bersaglio_finto.testo_grezzo = codice
    bersaglio_finto.stato_http = 500
    esiti["CODICE_HTTP"] = await verifica(utente, id_)
    bersaglio_finto.stato_http = 200
    impostazioni = await leggi_impostazioni(sessione)
    impostazioni.timeout_secondi = 1
    await sessione.commit()
    bersaglio_finto.ritardo = 5.0
    esiti["TEMPO_SCADUTO"] = await verifica(utente, id_)
    bersaglio_finto.ritardo = 0.0

    chiusa = porta_chiusa()
    cfg = configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{chiusa}/chat"})
    async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as c:
        await registra_e_accedi(c, "messaggi@example.org")
        id_chiuso = (await crea_ok(c, dati_bersaglio(url=f"{chiusa}/chat")))["id"]
        await genera(c, id_chiuso)
        esiti["ERRORE_DI_RETE"] = await verifica(c, id_chiuso)

    dns["altro.example.org"] = [[IP_PUBBLICO]]
    id_dns = (
        await crea_ok(
            utente,
            dati_bersaglio(
                url=f"http://altro.example.org:{urlsplit(bersaglio_finto.url).port}/chat"
            ),
        )
    )["id"]
    await genera(utente, id_dns)
    dns["altro.example.org"] = [["127.0.0.1"]]
    esiti["INDIRIZZO_VIETATO"] = await verifica(utente, id_dns)

    messaggi = [esito["messaggio"] for esito in esiti.values()]
    assert [esito["causa"] for esito in esiti.values()] == [
        "CODICE_ERRATO",
        "CODICE_ASSENTE",
        "CODICE_HTTP",
        "TEMPO_SCADUTO",
        "ERRORE_DI_RETE",
        "INDIRIZZO_VIETATO",
    ]
    assert len(set(messaggi)) == len(messaggi)
    for messaggio in messaggi:
        asserisci_messaggio_leggibile(messaggio)
    assert url_atteso in esiti["CODICE_ERRATO"]["messaggio"]
    assert url_atteso in esiti["CODICE_ASSENTE"]["messaggio"]
