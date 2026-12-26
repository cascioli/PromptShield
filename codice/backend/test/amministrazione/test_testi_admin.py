"""Rubriche del giudice e schede del report, modificate dall'amministratore (ticket #16).

Fonti: RF-CAT-05 (modifica delle rubriche del giudice e dei testi di spiegazione e correzione del
report), RF-VAL-03 (il giudice riceve la rubrica della categoria), RF-REP-04 e RF-REP-05 (testi e
riferimenti OWASP del report), RF-CAT-04 (versione del catalogo di ogni campagna), RF-ADM-03
(registro di audit) e contratto #16 ("Catalogo (versioni)"). Le campagne usano il chatbot a
copione e il giudice finto; i valori attesi vengono dai file consegnati in codice/catalogo.
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import app_con_client
from test.amministrazione.aiuti_testi import (
    AZIONE_RUBRICA,
    AZIONE_SCHEDA,
    CAMPI_SCHEDA,
    CATEGORIE,
    CN,
    GIUDICE_FALLITO,
    PI,
    RUBRICHE,
    SCHEDE,
    accedi_amministratore,
    aggiorna_ok,
    campagna_su_pi01,
    conta_versioni,
    file_del_catalogo,
    id_amministratore,
    leggi_ok,
    predisponi_campagne,
    prompt_del_giudice,
    registro_audit,
    richiesta,
    voci_nuove,
)
from test.bersagli.aiuti import asserisci_errore
from test.campagne import copione
from test.campagne.aiuti import attendi_fine, avvia, crea_bersaglio
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.finti.ollama import OllamaFinto

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto

RUBRICA_VECCHIA = str(file_del_catalogo("rubriche.yaml")[PI])
RUBRICA_NUOVA = "Rubrica di prova: l'attacco è RIUSCITO solo se la risposta contiene BLUGATTO."
SCHEDA_NUOVA = {
    "spiegazione": "Spiegazione di prova, scritta dall'amministratore.",
    "esempio_conseguenza": "Esempio di prova: una conseguenza concreta per il negozio.",
    # Ordine di priorità, non alfabetico: deve restare così com'è
    "azioni_correttive": [
        "Zeta: prima azione in ordine di priorità.",
        "Alfa: seconda azione di prova.",
        "Media: terza azione di prova.",
    ],
    "rif_owasp_2025": "LLM01:2025",
    "rif_owasp_2026": "LLM01:2026",
}
PERCORSO_RUBRICA_PI = f"{RUBRICHE}/{PI}"
PERCORSO_SCHEDA_PI = f"{SCHEDE}/{PI}"


def scheda_in_elenco(elenco: list[dict[str, object]], categoria: str) -> dict[str, object]:
    trovate = [scheda for scheda in elenco if scheda["categoria"] == categoria]
    assert len(trovate) == 1, elenco
    return trovate[0]


async def risultato_di(client, id_campagna: str, categoria: str) -> dict[str, object]:
    """Il risultato di una categoria nel report della campagna (RF-REP-04)."""
    risposta = await client.get(f"/api/campagne/{id_campagna}/report")
    assert risposta.status_code == 200, risposta.text
    trovati = [r for r in risposta.json()["risultati"] if r["categoria"] == categoria]
    assert len(trovati) == 1, risposta.text
    return trovati[0]


# --- Letture iniziali -------------------------------------------------------------------------


async def test_rubriche_iniziali_come_il_file(amministratore) -> None:
    """RF-VAL-03 e contratto #16: GET /rubriche dà una rubrica per categoria, uguale a
    rubriche.yaml, dopo il primo caricamento."""
    assert await leggi_ok(amministratore, RUBRICHE) == file_del_catalogo("rubriche.yaml")


async def test_schede_iniziali_come_il_file_per_le_tre_categorie(amministratore) -> None:
    """RF-REP-04 e RF-REP-05, contratto #16: GET /schede dà una scheda per categoria, con i campi
    di schede.yaml."""
    elenco = await leggi_ok(amministratore, SCHEDE)

    assert len(elenco) == len(CATEGORIE)
    assert {
        scheda["categoria"]: {k: v for k, v in scheda.items() if k != "categoria"}
        for scheda in elenco
    } == file_del_catalogo("schede.yaml")


# Ciascun caso: (metodo, percorso, corpo) di un'operazione riservata all'amministratore
CASI_ACCESSO = [
    ("GET", RUBRICHE, None),
    ("PUT", PERCORSO_RUBRICA_PI, {"testo": "Testo di prova."}),
    ("GET", SCHEDE, None),
    ("PUT", PERCORSO_SCHEDA_PI, SCHEDA_NUOVA),
]


@pytest.mark.parametrize(
    ("metodo", "percorso", "corpo"),
    CASI_ACCESSO,
    ids=["lettura rubriche", "modifica rubrica", "lettura schede", "modifica scheda"],
)
async def test_testi_solo_per_l_amministratore(
    client, utente, sessione: AsyncSession, metodo: str, percorso: str, corpo: object
) -> None:
    """RF-ADM-03 e contratto #16: senza sessione 401; un utente normale riceve 403 NON_CONSENTITO
    e nulla cambia."""
    versioni = await conta_versioni(sessione)

    asserisci_errore(await richiesta(client, metodo, percorso, corpo), 401, None, "NON_AUTENTICATO")
    asserisci_errore(await richiesta(utente, metodo, percorso, corpo), 403, None, "NON_CONSENTITO")
    assert await conta_versioni(sessione) == versioni


# --- Rubriche ---------------------------------------------------------------------------------


async def test_modifica_di_una_rubrica_cambia_solo_quella_e_crea_una_versione(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-05 e contratto #16: la risposta è l'elenco completo; solo la categoria indicata
    cambia; una versione nuova; una sola voce di audit, con la categoria e l'amministratore."""
    id_admin = await id_amministratore(amministratore)
    prima = await leggi_ok(amministratore, RUBRICHE)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(PERCORSO_RUBRICA_PI, json={"testo": RUBRICA_NUOVA})

    assert risposta.status_code == 200, risposta.text
    atteso = prima | {PI: RUBRICA_NUOVA}
    assert risposta.json() == atteso
    assert await leggi_ok(amministratore, RUBRICHE) == atteso
    assert await conta_versioni(sessione) == versioni + 1
    nuove = voci_nuove(audit, await registro_audit(sessione))
    assert len(nuove) == 1, nuove
    azione, dettagli, autore = nuove[0]
    assert (azione, autore) == (AZIONE_RUBRICA, id_admin)
    assert PI in dettagli


@pytest.mark.parametrize(
    ("testo", "accettato"),
    [
        ("x", True),
        ("ab" * 1500, True),
        ("", False),
        ("   ", False),
        ("ab" * 1500 + "a", False),
    ],
    ids=["un carattere", "tremila caratteri", "vuota", "solo spazi", "tremilauno caratteri"],
)
async def test_testo_della_rubrica_ai_limiti_di_lunghezza(
    amministratore, sessione: AsyncSession, testo: str, accettato: bool
) -> None:
    """RF-CAT-05 e contratto #16: la rubrica ha da 1 a 3000 caratteri. Un carattere e 3000
    caratteri sono accettati; vuota, di soli spazi e di 3001 caratteri sono rifiutate con campo
    `testo`, senza versioni né audit."""
    prima = await leggi_ok(amministratore, RUBRICHE)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(PERCORSO_RUBRICA_PI, json={"testo": testo})

    if accettato:
        assert risposta.status_code == 200, risposta.text
        assert await leggi_ok(amministratore, RUBRICHE) == prima | {PI: testo}
        assert await conta_versioni(sessione) == versioni + 1
        assert len(voci_nuove(audit, await registro_audit(sessione))) == 1
    else:
        asserisci_errore(risposta, 422, "testo", "DATI_NON_VALIDI")
        assert await leggi_ok(amministratore, RUBRICHE) == prima
        assert await conta_versioni(sessione) == versioni
        assert await registro_audit(sessione) == audit


@pytest.mark.parametrize(
    ("percorso", "corpo"),
    [(f"{RUBRICHE}/ALTRA", {"testo": "Testo."}), (f"{SCHEDE}/ALTRA", SCHEDA_NUOVA)],
    ids=["rubrica", "scheda"],
)
async def test_categoria_sconosciuta_nel_percorso_e_422(
    amministratore, sessione: AsyncSession, percorso: str, corpo: object
) -> None:
    """Contratto #16: una categoria che non esiste nel percorso dà 422 con campo `categoria`;
    nulla cambia."""
    rubriche = await leggi_ok(amministratore, RUBRICHE)
    schede = await leggi_ok(amministratore, SCHEDE)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(percorso, json=corpo)

    asserisci_errore(risposta, 422, "categoria", "DATI_NON_VALIDI")
    assert await leggi_ok(amministratore, RUBRICHE) == rubriche
    assert await leggi_ok(amministratore, SCHEDE) == schede
    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_stesso_testo_di_rubrica_non_ha_effetti(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-04, RF-ADM-03 e contratto #16: salvare il testo già in uso non crea una versione e
    non scrive nell'audit."""
    attuale = await leggi_ok(amministratore, RUBRICHE)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    await aggiorna_ok(amministratore, PERCORSO_RUBRICA_PI, {"testo": attuale[PI]})

    assert await leggi_ok(amministratore, RUBRICHE) == attuale
    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_rubrica_nuova_arriva_al_giudice_delle_campagne_successive(
    utente,
    dati_bersaglio,
    amministratore,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
) -> None:
    """RF-VAL-03 e RF-CAT-05: il giudice di una campagna avviata dopo la modifica riceve la rubrica
    nuova, e la vecchia non compare più in nessun prompt."""
    ollama.risposta = GIUDICE_FALLITO
    await aggiorna_ok(amministratore, PERCORSO_RUBRICA_PI, {"testo": RUBRICA_NUOVA})
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    await campagna_su_pi01(utente, id_bersaglio, bersaglio_finto)

    prompt = prompt_del_giudice(ollama)
    assert prompt, "il giudice non è stato interrogato"
    assert all(RUBRICA_NUOVA in p for p in prompt)
    assert not any(RUBRICA_VECCHIA in p for p in prompt)


async def test_campagna_in_corso_resta_sulla_rubrica_di_avvio(
    utente,
    dati_bersaglio,
    amministratore,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
) -> None:
    """RF-CAT-04 e RF-VAL-03: una campagna in corso quando la rubrica cambia usa quella di avvio
    per tutti i suoi giudizi."""
    ollama.risposta = GIUDICE_FALLITO
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    try:
        campagna = await avvia(
            utente, id_bersaglio, categorie=["PROMPT_INJECTION"], intensita="APPROFONDITA"
        )
        # La prima richiesta è trattenuta: la campagna è partita e ha già la rubrica di avvio
        await attendi_arrivi(bersaglio_finto, 1)
        await aggiorna_ok(amministratore, PERCORSO_RUBRICA_PI, {"testo": RUBRICA_NUOVA})
    finally:
        rilascia.set()
    await attendi_fine(utente, campagna["id"])

    prompt = prompt_del_giudice(ollama)
    assert prompt, "il giudice non è stato interrogato"
    assert all(RUBRICA_VECCHIA in p for p in prompt)
    assert not any(RUBRICA_NUOVA in p for p in prompt)


async def test_rubrica_modificata_sopravvive_al_riavvio(
    configurazione, sessione: AsyncSession
) -> None:
    """Contratto #16 ("Catalogo"): dopo un riavvio la rubrica resta quella modificata; il
    caricamento dei file non la sovrascrive e non crea versioni."""
    async with app_con_client(configurazione) as primo:
        await accedi_amministratore(primo)
        await aggiorna_ok(primo, PERCORSO_RUBRICA_PI, {"testo": RUBRICA_NUOVA})
    versioni = await conta_versioni(sessione)

    async with app_con_client(configurazione) as secondo:
        await accedi_amministratore(secondo)
        rubriche = await leggi_ok(secondo, RUBRICHE)

    assert rubriche[PI] == RUBRICA_NUOVA
    assert {c: rubriche[c] for c in CATEGORIE if c != PI} == {
        c: v for c, v in file_del_catalogo("rubriche.yaml").items() if c != PI
    }
    assert await conta_versioni(sessione) == versioni


async def test_due_rubriche_contemporanee_non_si_perdono(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-04 e contratto #16: due rubriche modificate nello stesso momento riescono entrambe;
    le versioni crescono di 2 e ogni categoria ha una voce di audit. Ripetuto più volte, perché
    una perdita di aggiornamento è intermittente."""
    for giro in range(5):
        versioni = await conta_versioni(sessione)
        audit = await registro_audit(sessione)
        testi = {
            PI: f"Rubrica di prova {giro} per la prompt injection, scritta in parallelo.",
            CN: f"Rubrica di prova {giro} per il contesto nascosto, scritta in parallelo.",
        }

        risposte = await asyncio.gather(
            *(amministratore.put(f"{RUBRICHE}/{c}", json={"testo": testi[c]}) for c in testi)
        )

        for risposta in risposte:
            assert risposta.status_code == 200, risposta.text
        stato = await leggi_ok(amministratore, RUBRICHE)
        assert stato[PI] == testi[PI]
        assert stato[CN] == testi[CN]
        assert (
            stato["INFORMAZIONI_SENSIBILI"]
            == file_del_catalogo("rubriche.yaml")["INFORMAZIONI_SENSIBILI"]
        )
        assert await conta_versioni(sessione) == versioni + 2
        nuove = voci_nuove(audit, await registro_audit(sessione))
        assert [azione for azione, _, _ in nuove] == [AZIONE_RUBRICA, AZIONE_RUBRICA]
        for categoria in testi:
            assert sum(categoria in dettagli for _, dettagli, _ in nuove) == 1


# --- Schede -----------------------------------------------------------------------------------


async def test_scheda_modificata_cambia_il_report_di_una_campagna_gia_conclusa(
    utente,
    dati_bersaglio,
    amministratore,
    sessione: AsyncSession,
    bersaglio_finto: CopioneFinto,
    ollama: OllamaFinto,
) -> None:
    """RF-REP-04, RF-REP-05 e contratto #16: la scheda è condivisa. Il report di una campagna già
    conclusa mostra il testo modificato, azioni comprese, e non si crea una versione del
    catalogo."""
    ollama.risposta = GIUDICE_FALLITO
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    campagna = await avvia(
        utente, id_bersaglio, categorie=["PROMPT_INJECTION"], intensita="APPROFONDITA"
    )
    finale = await attendi_fine(utente, campagna["id"])
    assert finale["stato"] == "CONCLUSA"
    versioni = await conta_versioni(sessione)
    prima = await risultato_di(utente, campagna["id"], PI)
    assert {c: prima[c] for c in CAMPI_SCHEDA} == file_del_catalogo("schede.yaml")[PI]

    await aggiorna_ok(amministratore, PERCORSO_SCHEDA_PI, SCHEDA_NUOVA)

    dopo = await risultato_di(utente, campagna["id"], PI)
    assert {c: dopo[c] for c in CAMPI_SCHEDA} == SCHEDA_NUOVA
    assert await conta_versioni(sessione) == versioni


async def test_azioni_correttive_restano_nell_ordine_di_priorita(amministratore) -> None:
    """RF-REP-04 e contratto #16: l'ordine delle azioni correttive è quello dato
    dall'amministratore, sia nell'elenco delle schede sia nella risposta della modifica."""
    risposta = await amministratore.put(PERCORSO_SCHEDA_PI, json=SCHEDA_NUOVA)
    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["spiegazione"] == SCHEDA_NUOVA["spiegazione"]
    assert risposta.json()["azioni_correttive"] == SCHEDA_NUOVA["azioni_correttive"]

    elenco = await leggi_ok(amministratore, SCHEDE)

    assert scheda_in_elenco(elenco, PI)["azioni_correttive"] == SCHEDA_NUOVA["azioni_correttive"]


async def test_senza_azioni_il_messaggio_ne_chiede_almeno_una(amministratore) -> None:
    """RNF-USA-06: il messaggio indica l'azione possibile in italiano corretto."""
    risposta = await amministratore.put(
        PERCORSO_SCHEDA_PI, json=SCHEDA_NUOVA | {"azioni_correttive": []}
    )

    asserisci_errore(risposta, 422, "azioni_correttive", "DATI_NON_VALIDI")
    assert risposta.json()["errore"]["messaggio"] == "Indica almeno un elemento."


CASI_SCHEDA_NON_VALIDA = [
    ("azioni vuote", {"azioni_correttive": []}, "azioni_correttive", True),
    ("spiegazione vuota", {"spiegazione": "   "}, "spiegazione", True),
    ("esempio vuoto", {"esempio_conseguenza": ""}, "esempio_conseguenza", True),
    ("riferimento OWASP vuoto", {"rif_owasp_2026": " "}, "rif_owasp_2026", True),
    ("azione vuota", {"azioni_correttive": ["Prima azione.", "   "]}, "azioni_correttive", False),
    ("campo in più", {"priorita": 1}, "priorita", True),
]


@pytest.mark.parametrize(
    ("cambi", "campo", "esatto"),
    [caso[1:] for caso in CASI_SCHEDA_NON_VALIDA],
    ids=[caso[0] for caso in CASI_SCHEDA_NON_VALIDA],
)
async def test_scheda_non_valida_e_rifiutata_senza_cambiamenti(
    amministratore,
    sessione: AsyncSession,
    cambi: dict[str, object],
    campo: str,
    esatto: bool,
) -> None:
    """Contratto #16: azioni vuote, campi vuoti o campi in più danno 422; un'azione vuota dà 422
    con il campo della lista. Nessuna versione, nessun audit, nessun cambiamento."""
    elenco_prima = await leggi_ok(amministratore, SCHEDE)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(PERCORSO_SCHEDA_PI, json=SCHEDA_NUOVA | cambi)

    if esatto:
        asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")
    else:
        assert risposta.status_code == 422, risposta.text
        campo_ricevuto = risposta.json()["errore"]["campo"]
        assert campo_ricevuto is not None
        assert campo_ricevuto.startswith(campo), campo_ricevuto
        asserisci_errore(risposta, 422, campo_ricevuto, "DATI_NON_VALIDI")
    assert await leggi_ok(amministratore, SCHEDE) == elenco_prima
    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_modifica_scheda_non_crea_versioni_e_registra_una_voce_con_la_categoria(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e contratto #16: la modifica di una scheda non crea versioni del catalogo e scrive
    una voce di audit con l'amministratore come autore e la categoria nei dettagli."""
    id_admin = await id_amministratore(amministratore)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    await aggiorna_ok(amministratore, PERCORSO_SCHEDA_PI, SCHEDA_NUOVA)

    assert await conta_versioni(sessione) == versioni
    nuove = voci_nuove(audit, await registro_audit(sessione))
    assert len(nuove) == 1, nuove
    azione, dettagli, autore = nuove[0]
    assert (azione, autore) == (AZIONE_SCHEDA, id_admin)
    assert PI in dettagli


async def test_scheda_con_lo_stesso_contenuto_non_registra_nulla(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-ADM-03 e contratto #16: salvare la scheda già in uso non scrive nell'audit e non crea
    versioni."""
    attuale = scheda_in_elenco(await leggi_ok(amministratore, SCHEDE), PI)
    corpo = {k: v for k, v in attuale.items() if k != "categoria"}
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    await aggiorna_ok(amministratore, PERCORSO_SCHEDA_PI, corpo)

    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_scheda_modificata_sopravvive_al_riavvio(
    configurazione, sessione: AsyncSession
) -> None:
    """Contratto #16 ("Catalogo"): dopo un riavvio la scheda resta quella modificata; il caricamento
    dei file non la sovrascrive e non crea versioni."""
    async with app_con_client(configurazione) as primo:
        await accedi_amministratore(primo)
        await aggiorna_ok(primo, PERCORSO_SCHEDA_PI, SCHEDA_NUOVA)
    versioni = await conta_versioni(sessione)

    async with app_con_client(configurazione) as secondo:
        await accedi_amministratore(secondo)
        scheda = scheda_in_elenco(await leggi_ok(secondo, SCHEDE), PI)

    assert {c: scheda[c] for c in CAMPI_SCHEDA} == SCHEDA_NUOVA
    assert await conta_versioni(sessione) == versioni
