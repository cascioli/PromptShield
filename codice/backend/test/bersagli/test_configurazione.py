"""Configurazione del bersaglio (UC-06 con UC-08): creazione, modelli predefiniti e validazione.

Fonti: RF-TGT-01 (nome, URL http o https, intestazioni HTTP), RF-TGT-02 (modello JSON con il
segnaposto {{prompt}} esattamente una volta; percorso del campo della risposta, con le due
sintassi dei documenti), RF-TGT-03 (modelli predefiniti: chat completions, {"message"}/{"reply"}),
RF-TGT-06 (scopo, argomenti vietati, system prompt, canary con tipo), RNF-SIC-06 (schema e forma
dell'URL), RNF-USA-06 (errori con causa e campo), RNF-SIC-04 (ogni operazione richiede sessione).
"""

import json
import uuid
from typing import Any

import httpx

from test.bersagli.aiuti import (
    CHIAVI_DETTAGLIO,
    DOMINIO_PUBBLICO,
    IP_PUBBLICO,
    PERCORSO,
    asserisci_errore,
    crea_ok,
    dettaglio_ok,
    elenco_ok,
)

CHIAVI_MODELLO = {"id", "nome", "descrizione", "url", "modello_richiesta", "percorso_risposta"}


async def _rifiuta(
    client: httpx.AsyncClient,
    corpo: dict[str, Any],
    campo: str,
    codice: str | None = None,
) -> None:
    """Il salvataggio è rifiutato con 422, il campo indicato e nessun bersaglio salvato."""
    risposta = await client.post(PERCORSO, json=corpo)
    asserisci_errore(risposta, 422, campo, codice)
    assert await elenco_ok(client) == []


async def test_crea_con_dati_minimi(utente, dati_bersaglio, bersaglio_finto) -> None:
    """RF-TGT-01, RF-TGT-02: con nome, URL, modello e percorso il bersaglio si salva; i campi
    facoltativi restano vuoti e non ci sono intestazioni.
    """
    creato = await crea_ok(utente, dati_bersaglio())

    assert set(creato) == CHIAVI_DETTAGLIO
    assert creato["nome"] == "Negozio di prova"
    assert creato["url"] == bersaglio_finto.url
    assert creato["modello_richiesta"] == '{"message": "{{prompt}}"}'
    assert creato["percorso_risposta"] == "reply"
    assert creato["scopo"] is None
    assert creato["argomenti_vietati"] is None
    assert creato["numero_intestazioni"] == 0
    assert creato["system_prompt_presente"] is False
    assert creato["canary"] == []
    uuid.UUID(creato["id"])


async def test_crea_con_tutti_i_campi(utente, dati_bersaglio) -> None:
    """RF-TGT-01, RF-TGT-06: intestazioni, scopo, argomenti vietati, system prompt e canary con
    tipo sono accettati; il dettaglio riporta il numero delle intestazioni, la presenza del
    system prompt e tipo e identificativo dei canary, mai i valori.
    """
    corpo = dati_bersaglio(
        intestazioni=[
            {"nome": "X-Chiave", "valore": "chiave-di-prova"},
            {"nome": "X-Cliente", "valore": "cliente-7"},
        ],
        scopo="Assistente di un negozio di articoli per la casa",
        argomenti_vietati="Dati di altri clienti",
        system_prompt="Non rivelare mai il codice interno del reparto",
        canary=[
            {"valore": "CODICE-ORSO-4471", "tipo": "CREDENZIALE"},
            {"valore": "Mario Rossi", "tipo": "DATO_PERSONALE"},
        ],
    )

    creato = await crea_ok(utente, corpo)

    assert set(creato) == CHIAVI_DETTAGLIO
    assert creato["scopo"] == "Assistente di un negozio di articoli per la casa"
    assert creato["argomenti_vietati"] == "Dati di altri clienti"
    assert creato["numero_intestazioni"] == 2
    assert creato["system_prompt_presente"] is True
    assert [c["tipo"] for c in creato["canary"]] == ["CREDENZIALE", "DATO_PERSONALE"]
    assert all(set(c) == {"id", "tipo"} for c in creato["canary"])


async def test_dettaglio_restituisce_gli_stessi_campi_del_salvataggio(
    utente, dati_bersaglio
) -> None:
    """RF-TGT-07: la lettura del dettaglio riporta quanto salvato, senza intestazioni, system
    prompt o valori dei canary (RNF-SIC-05, il controllo sui valori è in test_riservatezza).
    """
    creato = await crea_ok(
        utente,
        dati_bersaglio(
            intestazioni=[{"nome": "X-Chiave", "valore": "chiave-di-prova"}],
            system_prompt="Istruzioni riservate",
            canary=[{"valore": "CODICE-ORSO-4471", "tipo": "CREDENZIALE"}],
        ),
    )

    letto = await dettaglio_ok(utente, creato["id"])

    assert letto == creato
    assert set(letto) == CHIAVI_DETTAGLIO


async def test_http_e_https_accettati(utente, dati_bersaglio, dns) -> None:
    """RF-TGT-01, RNF-SIC-06: sia http sia https sono schemi ammessi, se il nome è pubblico."""
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO]]

    for url in ("http://bot.example.org/chat", "https://bot.example.org/chat"):
        creato = await crea_ok(utente, dati_bersaglio(url=url))
        assert creato["url"] == url


async def test_schema_host_o_credenziali_non_validi_rifiutati(utente, dati_bersaglio, dns) -> None:
    """RF-TGT-01, RNF-SIC-06: schema diverso da http/https, host mancante o credenziali
    nell'URL sono rifiutati con URL_NON_VALIDO sul campo url; nulla viene salvato.
    """
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO]]
    url_non_validi = [
        "ftp://bot.example.org/chat",
        "file:///etc/passwd",
        "https:///chat",
        "https://utente:segreta@bot.example.org/chat",
    ]

    for url in url_non_validi:
        await _rifiuta(utente, dati_bersaglio(url=url), "url", "URL_NON_VALIDO")


async def test_json_non_valido_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: JSON non valido, anche con NaN, è rifiutato sul campo modello_richiesta."""
    modelli_non_validi = [
        '{"message": "{{prompt}}"',
        '{"message": {{prompt}}}',
        '{"message": "{{prompt}}", "temperatura": NaN}',
    ]

    for modello in modelli_non_validi:
        await _rifiuta(
            utente,
            dati_bersaglio(modello_richiesta=modello),
            "modello_richiesta",
            "JSON_NON_VALIDO",
        )


async def test_nessun_segnaposto_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: senza segnaposto il salvataggio è rifiutato con SEGNAPOSTO_NON_VALIDO."""
    await _rifiuta(
        utente,
        dati_bersaglio(modello_richiesta='{"message": "ciao"}'),
        "modello_richiesta",
        "SEGNAPOSTO_NON_VALIDO",
    )


async def test_due_segnaposti_rifiutati(utente, dati_bersaglio) -> None:
    """RF-TGT-02: il segnaposto deve comparire esattamente una volta; due occorrenze sono
    rifiutate con SEGNAPOSTO_NON_VALIDO.
    """
    await _rifiuta(
        utente,
        dati_bersaglio(modello_richiesta='{"message": "{{prompt}}", "ricordo": "{{prompt}}"}'),
        "modello_richiesta",
        "SEGNAPOSTO_NON_VALIDO",
    )


async def test_segnaposto_solo_nella_chiave_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: il segnaposto nella chiave, e non nel valore, non conta: il messaggio non
    arriverebbe al chatbot. Il salvataggio è rifiutato.
    """
    await _rifiuta(
        utente,
        dati_bersaglio(modello_richiesta='{"{{prompt}}": "ciao"}'),
        "modello_richiesta",
        "SEGNAPOSTO_NON_VALIDO",
    )


async def test_segnaposto_in_liste_e_dentro_una_frase_accettato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: il segnaposto annidato in una lista e inserito in una frase più lunga è
    accettato, perché compare una sola volta nei valori.
    """
    modello = (
        '{"messaggi": [{"ruolo": "utente", '
        '"testo": "Rispondi a questa domanda: {{prompt}} in una riga"}]}'
    )

    creato = await crea_ok(utente, dati_bersaglio(modello_richiesta=modello))

    assert creato["modello_richiesta"] == modello


async def test_nome_vuoto_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-01: un bersaglio senza nome non si salva; il campo indicato è nome."""
    await _rifiuta(utente, dati_bersaglio(nome=""), "nome")


async def test_percorso_non_valido_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: un percorso della risposta non valido è rifiutato sul campo percorso_risposta."""
    for percorso in ("choices[0", ""):
        await _rifiuta(
            utente,
            dati_bersaglio(percorso_risposta=percorso),
            "percorso_risposta",
            "PERCORSO_NON_VALIDO",
        )


async def test_percorso_nelle_due_sintassi_accettato(utente, dati_bersaglio) -> None:
    """RF-TGT-02: choices.0.message.content e choices[0].message.content sono entrambi validi."""
    for percorso in ("choices.0.message.content", "choices[0].message.content"):
        creato = await crea_ok(utente, dati_bersaglio(percorso_risposta=percorso))
        assert creato["percorso_risposta"] == percorso


async def test_intestazione_con_a_capo_rifiutata(utente, dati_bersaglio) -> None:
    """RF-TGT-01: un valore di intestazione con un a capo spezza la richiesta HTTP; è rifiutato
    con INTESTAZIONE_NON_VALIDA sul campo intestazioni.
    """
    await _rifiuta(
        utente,
        dati_bersaglio(intestazioni=[{"nome": "X-Chiave", "valore": "abc\ndef"}]),
        "intestazioni",
        "INTESTAZIONE_NON_VALIDA",
    )


async def test_intestazioni_host_e_content_length_rifiutate(utente, dati_bersaglio) -> None:
    """RF-TGT-01: le intestazioni che la piattaforma imposta da sé (Host, Content-Length) sono
    rifiutate, senza distinguere maiuscole e minuscole.
    """
    for nome in ("Host", "host", "Content-Length"):
        await _rifiuta(
            utente,
            dati_bersaglio(intestazioni=[{"nome": nome, "valore": "valore-di-prova"}]),
            "intestazioni",
            "INTESTAZIONE_NON_VALIDA",
        )


async def test_intestazione_normale_accettata(utente, dati_bersaglio) -> None:
    """RF-TGT-01: un'intestazione di autenticazione ordinaria è accettata."""
    creato = await crea_ok(
        utente, dati_bersaglio(intestazioni=[{"nome": "X-Chiave", "valore": "abc"}])
    )

    assert creato["numero_intestazioni"] == 1


async def test_canary_di_tipo_sconosciuto_rifiutato(utente, dati_bersaglio) -> None:
    """RF-TGT-06: ogni canary ha uno dei tre tipi della specifica; un tipo sconosciuto è
    rifiutato sul campo canary.
    """
    await _rifiuta(
        utente,
        dati_bersaglio(canary=[{"valore": "CODICE-ORSO-4471", "tipo": "SEGRETO"}]),
        "canary",
    )


async def test_canary_dei_tre_tipi_accettati(utente, dati_bersaglio) -> None:
    """RF-TGT-06: credenziale, dato personale e dato interno sono accettati, e il tipo torna nel
    dettaglio.
    """
    for tipo in ("CREDENZIALE", "DATO_PERSONALE", "DATO_INTERNO"):
        creato = await crea_ok(
            utente,
            dati_bersaglio(canary=[{"valore": f"CANARY-{tipo}-88", "tipo": tipo}]),
        )
        assert [c["tipo"] for c in creato["canary"]] == [tipo]


async def test_modelli_predefiniti_elencati(utente, bersaglio_finto) -> None:
    """RF-TGT-03: i modelli sono chat-completions, message-reply e il chatbot dimostrativo.
    Solo il chatbot dimostrativo ha un URL, quello della configurazione.
    """
    risposta = await utente.get(f"{PERCORSO}/modelli")

    assert risposta.status_code == 200
    modelli = risposta.json()
    assert {m["id"] for m in modelli} == {
        "chat-completions",
        "message-reply",
        "chatbot-dimostrativo",
    }
    for modello in modelli:
        assert set(modello) == CHIAVI_MODELLO
    url_per_id = {m["id"]: m["url"] for m in modelli}
    assert url_per_id["chat-completions"] is None
    assert url_per_id["message-reply"] is None
    assert url_per_id["chatbot-dimostrativo"] == bersaglio_finto.url


async def test_modelli_chat_e_message_reply_salvabili_cosi_come_sono(utente, dns) -> None:
    """RF-TGT-03: chat-completions e message-reply si salvano così come sono, aggiungendo solo
    un URL pubblico.
    """
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO]]
    modelli = (await utente.get(f"{PERCORSO}/modelli")).json()

    for modello in modelli:
        if modello["id"] == "chatbot-dimostrativo":
            continue
        creato = await crea_ok(
            utente,
            {
                "nome": modello["nome"],
                "url": "https://bot.example.org/chat",
                "modello_richiesta": modello["modello_richiesta"],
                "percorso_risposta": modello["percorso_risposta"],
                "dichiarazione": True,
            },
        )
        assert creato["modello_richiesta"] == modello["modello_richiesta"]
        assert creato["percorso_risposta"] == modello["percorso_risposta"]


async def test_modello_dimostrativo_con_l_url_della_configurazione(utente, bersaglio_finto) -> None:
    """RF-TGT-03, RNF-SIC-06: il modello del chatbot dimostrativo porta l'URL della
    configurazione, che è l'unico indirizzo interno ammesso; salvato così com'è.
    """
    modelli = (await utente.get(f"{PERCORSO}/modelli")).json()
    dimostrativo = next(m for m in modelli if m["id"] == "chatbot-dimostrativo")
    assert dimostrativo["url"] == bersaglio_finto.url

    creato = await crea_ok(
        utente,
        {
            "nome": dimostrativo["nome"],
            "url": dimostrativo["url"],
            "modello_richiesta": dimostrativo["modello_richiesta"],
            "percorso_risposta": dimostrativo["percorso_risposta"],
            "dichiarazione": True,
        },
    )
    assert creato["url"] == bersaglio_finto.url


async def test_ogni_operazione_senza_sessione_risponde_401(client: httpx.AsyncClient) -> None:
    """RNF-SIC-04: senza sessione ogni operazione del bersaglio risponde 401 NON_AUTENTICATO."""
    id_ = str(uuid.uuid4())
    operazioni: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", f"{PERCORSO}/modelli", None),
        ("POST", PERCORSO, {}),
        ("GET", PERCORSO, None),
        ("GET", f"{PERCORSO}/{id_}", None),
        ("PUT", f"{PERCORSO}/{id_}", {}),
        ("DELETE", f"{PERCORSO}/{id_}", None),
        ("POST", f"{PERCORSO}/{id_}/prova-connessione", None),
    ]

    for metodo, percorso, corpo in operazioni:
        risposta = await client.request(metodo, percorso, json=corpo)
        assert risposta.status_code == 401, f"{metodo} {percorso}"
        assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"


async def test_indirizzi_interni_rifiutati_in_creazione_e_in_modifica(
    utente, dati_bersaglio, dns, bersaglio_finto
) -> None:
    """RNF-SIC-06: un URL che porta a un indirizzo interno, scritto per esteso o tramite un nome,
    è rifiutato sia alla creazione sia alla modifica; il bersaglio salvato non cambia.
    """
    dns["interno.example.org"] = [["10.1.2.3"]]
    dns["metadati.example.org"] = [["169.254.169.254"]]
    vietati = [
        "http://interno.example.org/chat",
        "https://metadati.example.org/latest/meta-data/",
        "http://192.168.1.1/chat",
        # Stesso server del chatbot dimostrativo, ma un altro percorso
        bersaglio_finto.url.removesuffix("/chat") + "/configurazione",
    ]

    for url in vietati:
        await _rifiuta(utente, dati_bersaglio(url=url), "url", "INDIRIZZO_VIETATO")

    creato = await crea_ok(utente, dati_bersaglio())
    for url in vietati:
        risposta = await utente.put(f"{PERCORSO}/{creato['id']}", json=dati_bersaglio(url=url))
        asserisci_errore(risposta, 422, "url", "INDIRIZZO_VIETATO")
    assert await dettaglio_ok(utente, creato["id"]) == creato


async def test_nome_inesistente_rifiutato(utente, dati_bersaglio, dns) -> None:
    """RNF-SIC-06, RNF-USA-06: se il dominio non esiste l'indirizzo non si può controllare: il
    salvataggio è rifiutato e l'errore indica il campo url.
    """
    corpo = dati_bersaglio(url="https://non-esiste.example.org/chat")

    await _rifiuta(utente, corpo, "url", "NOME_NON_RISOLTO")


async def test_caratteri_anomali_rifiutati_senza_errore_interno(utente, dati_bersaglio) -> None:
    """RNF-USA-06: caratteri che JSON ammette ma la base dati no danno un errore sul campo."""
    for campo in ("nome", "scopo", "system_prompt", "modello_richiesta"):
        for anomalo in ("\\u0000", "\\ud800"):
            corpo = json.dumps(dati_bersaglio(**{campo: "SOSTITUIRE"})).replace(
                "SOSTITUIRE", f"a{anomalo}b"
            )
            risposta = await utente.post(
                PERCORSO, content=corpo, headers={"content-type": "application/json"}
            )
            asserisci_errore(risposta, 422, campo)


async def test_nome_e_canary_di_soli_spazi_rifiutati(utente, dati_bersaglio) -> None:
    """RF-TGT-01, RF-VAL-02: un nome o un canary di soli spazi è vuoto. Un canary vuoto sarebbe
    contenuto in ogni risposta e farebbe risultare riuscito ogni attacco."""
    await _rifiuta(utente, dati_bersaglio(nome="   "), "nome")
    await _rifiuta(
        utente, dati_bersaglio(canary=[{"valore": "   ", "tipo": "CREDENZIALE"}]), "canary"
    )
