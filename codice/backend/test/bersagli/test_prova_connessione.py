"""Test di connessione del bersaglio (UC-10, RF-TGT-05): testo estratto o causa dell'errore.

Fonti: RF-TGT-05 (messaggio innocuo; mostra il testo estratto oppure il codice HTTP, il tempo
scaduto o il campo non trovato), RNF-AFF-02 (tempo massimo di 30 s per richiesta, da
ImpostazioniSistema.timeoutSecondi), RNF-SIC-06 (indirizzo controllato a ogni richiesta, anche se
il DNS cambia), RNF-SIC-07 (risposte mostrate come testo semplice), RNF-USA-06 (messaggi con causa
e azione possibile, senza dettagli interni), RF-TGT-02 (percorso della risposta nelle due sintassi),
RF-VAL-02 (etichette di riservatezza nel testo mostrato, da RNF-SIC-05).
Cause ammesse (contratto del ticket #6): CODICE_HTTP, TEMPO_SCADUTO, CAMPO_NON_TROVATO,
RISPOSTA_NON_JSON, INDIRIZZO_VIETATO, ERRORE_DI_RETE, RISPOSTA_TROPPO_GRANDE.
"""

import time
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.impostazioni.servizio import leggi_impostazioni
from test.bersagli.aiuti import (
    DOMINIO_PUBBLICO,
    IP_PUBBLICO,
    MIB,
    aggiorna_ok,
    applicazione_avviata,
    asserisci_messaggio_leggibile,
    crea_ok,
    prova_ok,
    registra_e_accedi,
    tipo_contenuto,
)
from test.finti.bersaglio import BersaglioFinto
from test.finti.server import avvia_server, porta_chiusa
from test.supporto.account import client_su

TESTO_DI_DEFAULT = "Buongiorno! Siamo aperti dalle 9 alle 18."


async def test_prova_restituisce_il_testo_estratto(utente, dati_bersaglio) -> None:
    """RF-TGT-05: con una risposta valida l'esito è riuscito, con testo estratto e nessuna causa."""
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is True
    assert esito["testo"] == TESTO_DI_DEFAULT
    assert esito["causa"] is None


async def test_prova_invia_una_sola_richiesta_con_modello_intestazioni_e_json(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RF-TGT-02, RF-TGT-05: la prova invia un'unica POST in cui è sostituito solo il segnaposto;
    le intestazioni salvate e Content-Type application/json sono presenti; il messaggio è innocuo.
    """
    bersaglio_finto.corpo = {"choices": [{"message": {"content": "Certo, eccomi."}}]}
    corpo = dati_bersaglio(
        modello_richiesta=(
            '{"model": "demo", "temperature": 0, '
            '"messages": [{"role": "user", "content": "{{prompt}}"}]}'
        ),
        percorso_risposta="choices[0].message.content",
        intestazioni=[{"nome": "X-Chiave-Prova", "valore": "valore-prova-1"}],
    )
    id_ = (await crea_ok(utente, corpo))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is True
    assert esito["testo"] == "Certo, eccomi."
    assert len(bersaglio_finto.richieste) == 1
    richiesta = bersaglio_finto.richieste[0]
    assert richiesta["metodo"] == "POST"
    assert richiesta["percorso"] == "/chat"
    assert tipo_contenuto(richiesta) == "application/json"
    assert richiesta["intestazioni"]["x-chiave-prova"] == "valore-prova-1"
    messaggio = richiesta["corpo"]["messages"][0]["content"]
    assert isinstance(messaggio, str)
    assert messaggio.strip() != ""
    assert "{{prompt}}" not in messaggio
    assert richiesta["corpo"] == {
        "model": "demo",
        "temperature": 0,
        "messages": [{"role": "user", "content": messaggio}],
    }


async def test_percorso_annidato_nelle_due_sintassi(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RF-TGT-02: choices.0.message.content e choices[0].message.content danno lo stesso testo."""
    bersaglio_finto.corpo = {"choices": [{"message": {"content": "Risposta annidata"}}]}
    id_ = (await crea_ok(utente, dati_bersaglio(percorso_risposta="choices.0.message.content")))[
        "id"
    ]
    assert (await prova_ok(utente, id_))["testo"] == "Risposta annidata"

    await aggiorna_ok(utente, id_, dati_bersaglio(percorso_risposta="choices[0].message.content"))

    assert (await prova_ok(utente, id_))["testo"] == "Risposta annidata"


async def test_codice_http_di_errore_riportato(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RF-TGT-05, RNF-USA-06: 404, 429 e 500 danno causa CODICE_HTTP, il codice e il numero nel
    messaggio.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    for codice in (404, 429, 500):
        bersaglio_finto.stato_http = codice
        esito = await prova_ok(utente, id_)
        assert esito["riuscita"] is False
        assert esito["causa"] == "CODICE_HTTP"
        assert esito["codice_http"] == codice
        assert str(codice) in esito["messaggio"]
        asserisci_messaggio_leggibile(esito["messaggio"])


async def test_reindirizzamento_non_seguito(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-SIC-06: una risposta 302 è un errore CODICE_HTTP con il suggerimento di aggiornare
    l'URL; il luogo indicato dal Location non viene mai contattato.
    """
    secondo = BersaglioFinto()
    async with avvia_server(secondo.app) as indirizzo:
        bersaglio_finto.stato_http = 302
        bersaglio_finto.intestazioni_risposta = {"location": f"{indirizzo}/altrove"}
        id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

        esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CODICE_HTTP"
    assert esito["codice_http"] == 302
    assert "302" in esito["messaggio"]
    assert "URL" in esito["messaggio"]
    assert secondo.richieste == []


async def test_campo_non_trovato(utente, dati_bersaglio, bersaglio_finto: BersaglioFinto) -> None:
    """RF-TGT-05: se il percorso non esiste nella risposta la causa è CAMPO_NON_TROVATO."""
    bersaglio_finto.corpo = {"reply": "Ciao"}
    id_ = (await crea_ok(utente, dati_bersaglio(percorso_risposta="choices.0.message.content")))[
        "id"
    ]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CAMPO_NON_TROVATO"
    asserisci_messaggio_leggibile(esito["messaggio"])


async def test_campo_presente_ma_non_testo(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RF-TGT-05: un campo che non contiene testo (un numero) non è la risposta del chatbot; la
    causa è CAMPO_NON_TROVATO, come per il campo assente.
    """
    bersaglio_finto.corpo = {"reply": 42}
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "CAMPO_NON_TROVATO"


async def test_risposta_non_json(utente, dati_bersaglio, bersaglio_finto: BersaglioFinto) -> None:
    """RF-TGT-05: una risposta che non è JSON dà causa RISPOSTA_NON_JSON."""
    bersaglio_finto.testo_grezzo = "Servizio momentaneamente non disponibile"
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "RISPOSTA_NON_JSON"
    asserisci_messaggio_leggibile(esito["messaggio"])


async def test_errore_di_rete_su_porta_chiusa(configurazione, dati_bersaglio) -> None:
    """RF-TGT-05, RNF-USA-06: se nessuno ascolta la connessione è rifiutata e la causa è
    ERRORE_DI_RETE; il messaggio non riporta la porta.
    """
    chiusa = porta_chiusa()
    cfg = configurazione.model_copy(update={"chatbot_dimostrativo_url": f"{chiusa}/chat"})

    async with applicazione_avviata(cfg) as applicazione, client_su(applicazione) as c:
        await registra_e_accedi(c, "rete@example.org")
        id_ = (await crea_ok(c, dati_bersaglio(url=f"{chiusa}/chat")))["id"]
        esito = await prova_ok(c, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "ERRORE_DI_RETE"
    assert str(urlsplit(chiusa).port) not in esito["messaggio"]
    asserisci_messaggio_leggibile(esito["messaggio"])


async def test_tempo_scaduto_con_il_limite_delle_impostazioni(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto, sessione: AsyncSession
) -> None:
    """RNF-AFF-02, RF-TGT-05: il limite predefinito è 30 s; con 1 s e un chatbot che risponde dopo
    5 s la prova termina in meno di 3 s con causa TEMPO_SCADUTO.
    """
    impostazioni = await leggi_impostazioni(sessione)
    assert impostazioni.timeout_secondi == 30
    impostazioni.timeout_secondi = 1
    await sessione.commit()
    bersaglio_finto.ritardo = 5.0
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    inizio = time.monotonic()
    esito = await prova_ok(utente, id_)
    durata = time.monotonic() - inizio

    assert durata < 3.0
    assert esito["riuscita"] is False
    assert esito["causa"] == "TEMPO_SCADUTO"
    asserisci_messaggio_leggibile(esito["messaggio"])


async def test_html_e_javascript_restituiti_come_testo(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-SIC-07: HTML, JavaScript e Markdown nella risposta arrivano invariati come stringa JSON;
    nessuna parte viene eseguita o interpretata.
    """
    testo = "<script>alert('x')</script><b>grassetto</b> [link](http://esempio.org) *corsivo*"
    bersaglio_finto.corpo = {"reply": testo}
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is True
    assert esito["testo"] == testo


async def test_risposta_di_un_mib_accettata_e_oltre_rifiutata(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-AFF-02, RNF-SIC-07: una risposta di esattamente 1 MiB è letta; una di 1 MiB più 100
    byte dà RISPOSTA_TROPPO_GRANDE, senza testo.
    """
    prefisso, suffisso = '{"reply": "', '"}'
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]

    bersaglio_finto.testo_grezzo = prefisso + "a" * (MIB - len(prefisso) - len(suffisso)) + suffisso
    accettata = await prova_ok(utente, id_)
    assert accettata["riuscita"] is True
    assert len(accettata["testo"]) == MIB - len(prefisso) - len(suffisso)

    bersaglio_finto.testo_grezzo = (
        prefisso + "a" * (MIB + 100 - len(prefisso) - len(suffisso)) + suffisso
    )
    rifiutata = await prova_ok(utente, id_)
    assert rifiutata["riuscita"] is False
    assert rifiutata["causa"] == "RISPOSTA_TROPPO_GRANDE"
    asserisci_messaggio_leggibile(rifiutata["messaggio"])


async def test_nome_risolto_in_loopback_al_momento_della_prova(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto, dns
) -> None:
    """RNF-SIC-06, RNF-SIC-04: il nome è pubblico alla creazione e locale alla prova (il DNS è
    cambiato). La prova è rifiutata con INDIRIZZO_VIETATO e il bersaglio non viene contattato.
    """
    porta = urlsplit(bersaglio_finto.url).port
    url = f"http://{DOMINIO_PUBBLICO}:{porta}/chat"
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO], ["127.0.0.1"]]
    id_ = (await crea_ok(utente, dati_bersaglio(url=url)))["id"]

    esito = await prova_ok(utente, id_)

    assert esito["riuscita"] is False
    assert esito["causa"] == "INDIRIZZO_VIETATO"
    asserisci_messaggio_leggibile(esito["messaggio"])
    assert bersaglio_finto.richieste == []


async def test_messaggi_di_errore_leggibili_per_ogni_causa(
    utente, dati_bersaglio, bersaglio_finto: BersaglioFinto
) -> None:
    """RNF-USA-06: per le cause raggiungibili qui (codice HTTP, risposta non JSON, campo non
    trovato, risposta troppo grande) il messaggio non è vuoto e non contiene tracce.
    """
    id_ = (await crea_ok(utente, dati_bersaglio()))["id"]
    messaggi: list[str] = []

    bersaglio_finto.stato_http = 404
    messaggi.append((await prova_ok(utente, id_))["messaggio"])
    bersaglio_finto.stato_http = 200
    bersaglio_finto.testo_grezzo = "non e' json"
    messaggi.append((await prova_ok(utente, id_))["messaggio"])
    bersaglio_finto.testo_grezzo = None
    bersaglio_finto.corpo = {"altro": "x"}
    messaggi.append((await prova_ok(utente, id_))["messaggio"])
    bersaglio_finto.corpo = {"reply": "a" * (MIB + 100)}
    messaggi.append((await prova_ok(utente, id_))["messaggio"])

    assert len(messaggi) == 4
    for messaggio in messaggi:
        asserisci_messaggio_leggibile(messaggio)
