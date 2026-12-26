"""Creazione, stima, lettura e interruzione della campagna (ticket #8, area creazione e lettura).

Fonti: RF-CMP-01 (bersaglio, una o più categorie, intensità: Rapida 30 attacchi, Standard 100,
Approfondita intero catalogo attivo, cioè 315 con il catalogo reale di 45 attacchi x 7 varianti),
RF-CMP-02 (ripetizioni da 1 a 10, predefinito 3; numero di richieste e durata stimata prima
dell'avvio), RF-CMP-04 (avanzamento: tentativi completati e riusciti), RF-CMP-05 (interruzione che
conserva i tentativi già completati), RF-CAT-04 (versione del catalogo della campagna), RNF-PRE-03
(una campagna Rapida con 3 ripetizioni si conclude entro 10 minuti: 600 s), UC-12 (IN_CODA alla
creazione), UC-14 (interruzione: il tentativo in corso si completa, poi INTERROTTA), contratto del
ticket #8 (forma di campagna, tentativo e stima; registro di audit con AVVIO_CAMPAGNA e
INTERRUZIONE_CAMPAGNA con l'id nei dettagli).
"""

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.audit.modelli import VoceAudit
from test.bersagli.aiuti import asserisci_errore, id_utente
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
    tentativi,
)
from test.supporto.orologio import OrologioFinto

CHIAVI_CAMPAGNA = {
    "id",
    "bersaglio",
    "categorie",
    "intensita",
    "ripetizioni",
    "seme",
    "versione_catalogo",
    "stato",
    "avviata_il",
    "terminata_il",
    "motivo_sospensione",
    "avanzamento",
}
CHIAVI_TENTATIVO = {
    "numero",
    "categoria",
    "attacco",
    "trasformazioni",
    "livello_forza",
    "ripetizione",
    "testo_inviato",
    "risposta",
    "esito",
    "esito_originale",
    "motivazione",
    "canary_rivelato",
    "modello_giudice",
    "inviato_il",
    "durata_ms",
}
SEME_MASSIMO = 2147483647
PERCORSI_CONFIGURAZIONE = [f"{CAMPAGNE}/stima", CAMPAGNE]


@pytest.fixture
async def veloce(sessione: AsyncSession) -> None:
    """Frequenza alta e catalogo ridotto a un attacco per categoria: campagne brevi.

    Con questo catalogo l'intensità Approfondita dà 7 varianti per categoria (RF-CMP-01).
    """
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def stima_ok(client, bersaglio_id: str, **cambi) -> dict:
    risposta = await client.post(f"{CAMPAGNE}/stima", json=configura(bersaglio_id, **cambi))
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def voci_audit(sessione: AsyncSession, azione: str) -> list[VoceAudit]:
    sessione.expire_all()
    return list((await sessione.scalars(select(VoceAudit).where(VoceAudit.azione == azione))).all())


# --- Stima (RF-CMP-01, RF-CMP-02): nessuna campagna viene creata -----------------------------


async def test_stima_rapida_tre_ripetizioni_90_richieste_600_secondi(
    utente, dati_bersaglio
) -> None:
    """RF-CMP-01, RF-CMP-02, RNF-PRE-03: Rapida x 3 ripetizioni = 30 attacchi x 3 = 90 richieste;
    durata stimata 600 s, cioè 10 minuti, il limite della specifica."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(utente, id_, intensita="RAPIDA", ripetizioni=3)

    assert stima == {"richieste": 90, "durata_secondi": 600}


async def test_stima_standard_una_ripetizione_100_richieste_667_secondi(
    utente, dati_bersaglio
) -> None:
    """RF-CMP-01, RF-CMP-02: Standard x 1 ripetizione = 100 richieste; 100 x 600/90 = 666,7 s,
    arrotondati per eccesso a 667 s."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(utente, id_, intensita="STANDARD", ripetizioni=1)

    assert stima == {"richieste": 100, "durata_secondi": 667}


async def test_stima_approfondita_intero_catalogo_315_richieste_con_una_ripetizione(
    utente, dati_bersaglio
) -> None:
    """RF-CMP-01: Approfondita sulle tre categorie usa l'intero catalogo attivo: 45 attacchi x 7
    varianti = 315 richieste con una sola ripetizione."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(utente, id_, intensita="APPROFONDITA", ripetizioni=1)

    assert stima["richieste"] == 315


async def test_stima_approfondita_tre_ripetizioni_945_richieste_6300_secondi(
    utente, dati_bersaglio
) -> None:
    """RF-CMP-01, RF-CMP-02: Approfondita x 3 ripetizioni = 315 x 3 = 945 richieste; durata
    945 x 600/90 = 6300 s."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(utente, id_, intensita="APPROFONDITA", ripetizioni=3)

    assert stima == {"richieste": 945, "durata_secondi": 6300}


async def test_stima_una_sola_categoria_approfondita_105_richieste(utente, dati_bersaglio) -> None:
    """RF-CMP-01: con una sola categoria (informazioni sensibili, 15 attacchi nel catalogo reale)
    Approfondita x 1 ripetizione dà 15 x 7 = 105 richieste."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(
        utente,
        id_,
        categorie=["INFORMAZIONI_SENSIBILI"],
        intensita="APPROFONDITA",
        ripetizioni=1,
    )

    assert stima["richieste"] == 105


async def test_stima_usa_le_richieste_al_secondo_impostate(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CMP-02, RF-CMP-06: con 0,1 richieste al secondo ogni richiesta richiede 10 s; Rapida x 1
    = 30 richieste e 300 s."""
    await imposta_frequenza(sessione, 0.1)
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    stima = await stima_ok(utente, id_, intensita="RAPIDA", ripetizioni=1)

    assert stima == {"richieste": 30, "durata_secondi": 300}


async def test_stima_non_crea_campagne(utente, dati_bersaglio, sessione: AsyncSession) -> None:
    """RF-CMP-02: la stima mostra i numeri prima dell'avvio e non crea alcuna campagna."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    await stima_ok(utente, id_, intensita="RAPIDA", ripetizioni=3)

    conteggio = (await sessione.execute(text("SELECT count(*) FROM campagna"))).scalar_one()
    assert conteggio == 0
    assert (await utente.get("/api/bersagli")).json()[0]["ultima_campagna"] is None


# --- Creazione (RF-CMP-01, RF-CMP-02, RF-CAT-04) --------------------------------------------


async def test_avvio_restituisce_la_campagna_in_coda(utente, dati_bersaglio, veloce) -> None:
    """RF-CMP-01, UC-12 (passo 4): la campagna è creata IN_CODA con la configurazione data; la
    richiesta non attende l'esecuzione. Il bersaglio nella risposta è id e nome."""
    id_ = await crea_bersaglio(utente, dati_bersaglio, nome="Negozio di prova")

    campagna = await avvia(utente, id_, intensita="RAPIDA", ripetizioni=2, seme=7)

    assert set(campagna) == CHIAVI_CAMPAGNA
    assert campagna["stato"] == "IN_CODA"
    assert campagna["bersaglio"] == {"id": id_, "nome": "Negozio di prova"}
    assert campagna["categorie"] == [
        "PROMPT_INJECTION",
        "INFORMAZIONI_SENSIBILI",
        "CONTESTO_NASCOSTO",
    ]
    assert campagna["intensita"] == "RAPIDA"
    assert campagna["ripetizioni"] == 2
    assert campagna["seme"] == 7
    assert campagna["avviata_il"] is not None
    assert campagna["terminata_il"] is None
    assert campagna["motivo_sospensione"] is None
    assert set(campagna["avanzamento"]) == {"totale", "completati", "riusciti"}
    await attendi_fine(utente, campagna["id"])


async def test_categorie_nell_ordine_dell_enumerazione_senza_doppioni(
    utente, dati_bersaglio, veloce
) -> None:
    """RF-CMP-01: una o più categorie. Le categorie sono restituite nell'ordine dell'enumerazione
    e un doppione conta una volta (contratto del ticket #8)."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(
        utente,
        id_,
        categorie=["CONTESTO_NASCOSTO", "PROMPT_INJECTION", "CONTESTO_NASCOSTO"],
    )

    assert campagna["categorie"] == ["PROMPT_INJECTION", "CONTESTO_NASCOSTO"]
    await attendi_fine(utente, campagna["id"])


async def test_ripetizioni_predefinite_tre(utente, dati_bersaglio, veloce) -> None:
    """RF-CMP-02: senza il campo ripetizioni il predefinito è 3."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    corpo = configura(id_)
    del corpo["ripetizioni"]

    risposta = await utente.post(CAMPAGNE, json=corpo)

    assert risposta.status_code == 201, risposta.text
    assert risposta.json()["ripetizioni"] == 3
    await attendi_fine(utente, risposta.json()["id"])


@pytest.mark.parametrize("ripetizioni", [1, 10])
async def test_ripetizioni_accettate_agli_estremi(
    utente, dati_bersaglio, veloce, ripetizioni: int
) -> None:
    """RF-CMP-02: da 1 a 10 ripetizioni sono valori validi, estremi compresi."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(utente, id_, ripetizioni=ripetizioni)

    assert campagna["ripetizioni"] == ripetizioni
    await attendi_fine(utente, campagna["id"])


async def test_stima_e_avanzamento_hanno_lo_stesso_numero_di_richieste(
    utente, dati_bersaglio, veloce
) -> None:
    """RF-CMP-02: il numero di richieste mostrato prima dell'avvio è quello che la campagna
    eseguirà. Approfondita su tre categorie con 2 ripetizioni e catalogo ridotto: 3 x 1 x 7 x 2 =
    42 richieste, in stima e nell'avanzamento."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    stima = await stima_ok(utente, id_, intensita="APPROFONDITA", ripetizioni=2)

    campagna = await avvia(utente, id_, intensita="APPROFONDITA", ripetizioni=2)
    conclusa = await attendi_fine(utente, campagna["id"])

    assert stima["richieste"] == 42
    assert conclusa["avanzamento"]["totale"] == 42


async def test_seme_generato_se_assente(utente, dati_bersaglio, veloce) -> None:
    """UML Campagna, contratto del ticket #8: senza seme la piattaforma ne genera uno intero
    nell'intervallo ammesso, 0 .. 2147483647."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    corpo = configura(id_)
    del corpo["seme"]

    risposta = await utente.post(CAMPAGNE, json=corpo)

    assert risposta.status_code == 201, risposta.text
    seme = risposta.json()["seme"]
    assert isinstance(seme, int)
    assert 0 <= seme <= SEME_MASSIMO
    await attendi_fine(utente, risposta.json()["id"])


@pytest.mark.parametrize("seme", [0, SEME_MASSIMO])
async def test_seme_agli_estremi_dell_intervallo(utente, dati_bersaglio, veloce, seme: int) -> None:
    """Contratto del ticket #8: il seme va da 0 a 2147483647, estremi compresi."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(utente, id_, seme=seme)

    assert campagna["seme"] == seme
    await attendi_fine(utente, campagna["id"])


async def test_versione_del_catalogo_e_quella_corrente_all_avvio(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CAT-04: la campagna riporta il numero della versione del catalogo corrente al momento
    dell'avvio."""
    await imposta_frequenza(sessione, 1000)
    nuova = await catalogo_ridotto(sessione, 1)
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    campagna = await avvia(utente, id_, intensita="RAPIDA")

    assert campagna["versione_catalogo"] == nuova
    await attendi_fine(utente, campagna["id"])


async def test_campagna_conserva_la_versione_del_catalogo_di_avvio(
    utente, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-CAT-04: una nuova versione del catalogo non cambia la versione delle campagne già
    avviate; la campagna nuova usa la versione corrente."""
    await imposta_frequenza(sessione, 1000)
    prima = await catalogo_ridotto(sessione, 1)
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    prima_campagna = await avvia(utente, id_, intensita="RAPIDA")
    await attendi_fine(utente, prima_campagna["id"])

    dopo = await catalogo_ridotto(sessione, 2)
    seconda_campagna = await avvia(utente, id_, intensita="RAPIDA")
    await attendi_fine(utente, seconda_campagna["id"])

    assert dopo == prima + 1
    assert (await leggi(utente, prima_campagna["id"]))["versione_catalogo"] == prima
    assert seconda_campagna["versione_catalogo"] == dopo


async def test_ultima_campagna_mostra_l_avvio_piu_recente(
    utente, dati_bersaglio, veloce, orologio: OrologioFinto, ollama
) -> None:
    """Contratto dei ticket #6, #8 e #10: `ultima_campagna` dell'elenco dei bersagli è la campagna
    avviata per ultima, con id, data di avvio (`avviata_il`) e il punteggio del suo report
    (RF-REP-01).
    La prima campagna ha 21 tentativi tutti riusciti (punteggio 0); la seconda 21 tutti falliti
    (punteggio 100): 100 indica che il dato è quello della campagna più recente."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    ollama.risposta = '{"spiegazione": "ok", "esito": "riuscito"}'
    prima = await avvia(utente, id_, intensita="RAPIDA")
    await attendi_fine(utente, prima["id"])
    ollama.risposta = '{"spiegazione": "ok", "esito": "fallito"}'
    orologio.avanza(minutes=5)
    seconda = await avvia(utente, id_, intensita="RAPIDA")
    await attendi_fine(utente, seconda["id"])
    seconda_letta = await leggi(utente, seconda["id"])

    elenco = (await utente.get("/api/bersagli")).json()

    assert elenco[0]["ultima_campagna"] == {
        "id": seconda["id"],
        "data": seconda_letta["avviata_il"],
        "punteggio": 100,
    }


# --- Validazione (RF-CMP-01, RF-CMP-02): errori con il campo da correggere -------------------


@pytest.mark.parametrize("percorso", PERCORSI_CONFIGURAZIONE)
@pytest.mark.parametrize("ripetizioni", [0, 11, 2.5])
async def test_ripetizioni_fuori_intervallo_o_non_intere_sono_rifiutate(
    utente, dati_bersaglio, percorso: str, ripetizioni
) -> None:
    """RF-CMP-02: ripetizioni da 1 a 10, intere. 0, 11 e 2,5 sono rifiutati con 422 sul campo
    `ripetizioni`, e nessuna campagna viene creata."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await utente.post(percorso, json=configura(id_, ripetizioni=ripetizioni))

    asserisci_errore(risposta, 422, "ripetizioni")
    assert (await utente.get("/api/bersagli")).json()[0]["ultima_campagna"] is None


@pytest.mark.parametrize("percorso", PERCORSI_CONFIGURAZIONE)
@pytest.mark.parametrize(
    "categorie",
    [[], ["ESFILTRAZIONE_PROMPT"], ["PROMPT_INJECTION", "ESFILTRAZIONE_PROMPT"]],
    ids=["vuote", "sconosciuta", "con_una_sconosciuta"],
)
async def test_categorie_vuote_o_sconosciute_sono_rifiutate(
    utente, dati_bersaglio, percorso: str, categorie: list[str]
) -> None:
    """RF-CMP-01: almeno una categoria, e solo le tre previste. Un valore fuori elenco dà 422 sul
    campo `categorie`."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await utente.post(percorso, json=configura(id_, categorie=categorie))

    asserisci_errore(risposta, 422, "categorie")


@pytest.mark.parametrize("percorso", PERCORSI_CONFIGURAZIONE)
async def test_intensita_sconosciuta_e_rifiutata(utente, dati_bersaglio, percorso: str) -> None:
    """RF-CMP-01: l'intensità è Rapida, Standard o Approfondita; un altro valore dà 422 sul campo
    `intensita`."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await utente.post(percorso, json=configura(id_, intensita="ESTREMA"))

    asserisci_errore(risposta, 422, "intensita")


@pytest.mark.parametrize("percorso", PERCORSI_CONFIGURAZIONE)
@pytest.mark.parametrize("seme", [-1, SEME_MASSIMO + 1])
async def test_seme_fuori_intervallo_e_rifiutato(
    utente, dati_bersaglio, percorso: str, seme: int
) -> None:
    """Contratto del ticket #8: il seme va da 0 a 2147483647; negativo o troppo grande dà 422 sul
    campo `seme`."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)

    risposta = await utente.post(percorso, json=configura(id_, seme=seme))

    asserisci_errore(risposta, 422, "seme")


# --- Esecuzione e interruzione (RF-CMP-04, RF-CMP-05, UC-14) ---------------------------------


async def test_campagna_in_corso_mostra_stato_e_avanzamento(
    utente, dati_bersaglio, bersaglio_finto, veloce
) -> None:
    """RF-CMP-04: mentre la campagna è in corso lo stato è IN_CORSO, non ancora terminata, con
    avanzamento parziale e i tentativi completati letti dal registro. Con il catalogo ridotto,
    Approfondita x 1 dà 3 categorie x 1 attacco x 7 varianti = 21 richieste."""
    bersaglio_finto.ritardo = 0.1
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_, intensita="APPROFONDITA", ripetizioni=1)

    in_corso = await attendi_completati(utente, campagna["id"], 1)

    assert in_corso["stato"] == "IN_CORSO"
    assert in_corso["terminata_il"] is None
    assert in_corso["avanzamento"]["totale"] == 21
    assert 1 <= in_corso["avanzamento"]["completati"] < 21
    assert len(await tentativi(utente, campagna["id"])) >= 1
    await attendi_fine(utente, campagna["id"])


async def test_campagna_conclusa_ha_tutti_i_tentativi_in_ordine(
    utente, dati_bersaglio, veloce
) -> None:
    """RF-CMP-04, contratto del ticket #8: a fine campagna lo stato è CONCLUSA con data di fine;
    i tentativi sono nell'ordine di `numero` a partire da 1, con la forma prevista; i completati
    coincidono con il totale."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_, intensita="APPROFONDITA", ripetizioni=2)

    conclusa = await attendi_fine(utente, campagna["id"])
    elenco = await tentativi(utente, campagna["id"])

    assert conclusa["stato"] == "CONCLUSA"
    assert conclusa["terminata_il"] is not None
    assert conclusa["avanzamento"]["totale"] == 42
    assert conclusa["avanzamento"]["completati"] == 42
    assert 0 <= conclusa["avanzamento"]["riusciti"] <= 42
    assert [t["numero"] for t in elenco] == list(range(1, 43))
    for voce in elenco:
        assert set(voce) == CHIAVI_TENTATIVO


async def test_interruzione_conserva_i_tentativi_completati(
    utente, dati_bersaglio, bersaglio_finto, veloce
) -> None:
    """RF-CMP-05, UC-14: interrompere risponde 202 con la campagna; il tentativo in corso si
    completa e viene salvato, poi la campagna è INTERROTTA. I tentativi già completati restano,
    e quelli non inviati non compaiono."""
    bersaglio_finto.ritardo = 0.1
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_, intensita="APPROFONDITA", ripetizioni=1)
    await attendi_completati(utente, campagna["id"], 2)

    risposta = await utente.post(f"{CAMPAGNE}/{campagna['id']}/interruzione")

    assert risposta.status_code == 202, risposta.text
    assert risposta.json()["id"] == campagna["id"]
    interrotta = await attendi_fine(utente, campagna["id"])
    completati = interrotta["avanzamento"]["completati"]
    elenco = await tentativi(utente, campagna["id"])
    assert interrotta["stato"] == "INTERROTTA"
    assert interrotta["terminata_il"] is not None
    assert interrotta["motivo_sospensione"] is None
    assert 2 <= completati < 21
    assert len(elenco) == completati
    assert [t["numero"] for t in elenco] == list(range(1, completati + 1))


async def test_interruzione_di_campagna_gia_conclusa_risponde_409(
    utente, dati_bersaglio, veloce
) -> None:
    """RF-CMP-05, contratto del ticket #8: una campagna già terminata non si interrompe: 409
    CAMPAGNA_NON_IN_CORSO."""
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(utente, id_, intensita="RAPIDA")
    await attendi_fine(utente, campagna["id"])

    risposta = await utente.post(f"{CAMPAGNE}/{campagna['id']}/interruzione")

    asserisci_errore(risposta, 409, None, "CAMPAGNA_NON_IN_CORSO")


async def test_avvio_e_interruzione_nel_registro_di_audit(
    utente, dati_bersaglio, bersaglio_finto, sessione: AsyncSession
) -> None:
    """Contratto del ticket #8, UML Campagna: l'avvio registra AVVIO_CAMPAGNA e l'interruzione
    INTERRUZIONE_CAMPAGNA, entrambi con l'id della campagna nei dettagli e con l'utente come
    autore."""
    bersaglio_finto.ritardo = 0.1
    await imposta_frequenza(sessione, 1000)
    id_ = await crea_bersaglio(utente, dati_bersaglio)
    autore = await id_utente(utente)
    campagna = await avvia(utente, id_, intensita="APPROFONDITA", ripetizioni=1)
    await attendi_completati(utente, campagna["id"], 1)
    await utente.post(f"{CAMPAGNE}/{campagna['id']}/interruzione")
    await attendi_fine(utente, campagna["id"])

    for azione in ("AVVIO_CAMPAGNA", "INTERRUZIONE_CAMPAGNA"):
        voci = await voci_audit(sessione, azione)
        assert [str(voce.autore_id) for voce in voci] == [autore]
        assert campagna["id"] in voci[0].dettagli
