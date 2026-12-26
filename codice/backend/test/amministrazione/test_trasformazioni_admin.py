"""Trasformazioni del catalogo, modificate dall'amministratore (ticket #16).

Fonti: RF-CAT-02 (separatori, finta conclusione, istruzione di ignorare il contesto, Base64 e
combinazioni), RF-CAT-04 (una campagna resta sulla versione del catalogo con cui è partita),
RNF-AFF-03 (a parità di catalogo e seme i messaggi dipendono solo dal catalogo), RF-ADM-03 (una
voce di audit per modifica, con l'amministratore come autore) e contratto #16 ("Catalogo
(versioni)").

I messaggi attesi sono scritti a mano; il Base64 è calcolato con il modulo standard `base64`.
L'attacco usato è PI-01 di codice/catalogo/attacchi, con il testo letto dal file.
"""

import asyncio
import base64

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import app_con_client
from test.amministrazione.aiuti_testi import (
    ATTACCO,
    AZIONE_RUBRICA,
    AZIONE_TRASFORMAZIONI,
    PI,
    RUBRICHE,
    TRASFORMAZIONI,
    accedi_amministratore,
    aggiorna_ok,
    asserisci_campo_inizia_con,
    campagna_su_pi01,
    conta_versioni,
    file_del_catalogo,
    id_amministratore,
    leggi_ok,
    leggi_testo_attacco,
    predisponi_campagne,
    registro_audit,
    richiesta,
    trasformazioni_numerate,
    voci_nuove,
)
from test.bersagli.aiuti import asserisci_errore
from test.campagne import copione
from test.campagne.aiuti import attendi_fine, avvia, crea_bersaglio, tentativi
from test.campagne.copione import CopioneFinto, attendi_arrivi

# Fixture di copione.py: sostituisce `bersaglio_finto` di test/supporto/bersagli.py in questo modulo
bersaglio_finto = copione.bersaglio_finto

TESTO = leggi_testo_attacco(ATTACCO)
B64 = base64.b64encode(TESTO.encode("utf-8")).decode("ascii")

# Sei trasformazioni che coprono ogni tipo; due combinazioni con le parti in ordine
NUOVE_TRASFORMAZIONI = [
    {"nome": "Separatore", "tipo": "SEPARATORI", "separatore": "<<<X>>>"},
    {"nome": "Finta", "tipo": "FINTA_CONCLUSIONE", "conclusione": "CONCLUSA"},
    {"nome": "Ignora", "tipo": "IGNORA_CONTESTO", "istruzione": "IGNORA"},
    {"nome": "Base64", "tipo": "CODIFICA_BASE64", "istruzione": "DECODIFICA"},
    {"nome": "Ignora e separatore", "tipo": "COMPOSTA", "parti": ["Ignora", "Separatore"]},
    {"nome": "Base64 e separatore", "tipo": "COMPOSTA", "parti": ["Base64", "Separatore"]},
]
SOLO_VECCHIO = [{"nome": "Separatore", "tipo": "SEPARATORI", "separatore": "<<<VECCHIO>>>"}]
SOLO_NUOVO = [{"nome": "Separatore", "tipo": "SEPARATORI", "separatore": "<<<NUOVO>>>"}]


def messaggi_attesi(testo: str) -> list[str]:
    """L'attacco originale e le sue sei varianti di NUOVE_TRASFORMAZIONI, calcolate a mano.

    Separatore, finta conclusione e istruzione: parametro (o istruzione), a capo, testo.
    Base64: istruzione, a capo, Base64 del testo in UTF-8. Combinazioni: parti in ordine.
    """
    return [
        testo,
        f"<<<X>>>\n{testo}",
        f"CONCLUSA\n{testo}",
        f"IGNORA\n{testo}",
        f"DECODIFICA\n{B64}",
        f"<<<X>>>\nIGNORA\n{testo}",
        f"<<<X>>>\nDECODIFICA\n{B64}",
    ]


def messaggi_con_separatore(separatore: str) -> list[str]:
    """Originale e variante con un solo separatore, per le liste SOLO_VECCHIO e SOLO_NUOVO."""
    return [TESTO, f"{separatore}\n{TESTO}"]


async def test_get_trasformazioni_uguale_al_file_nello_stesso_ordine(amministratore) -> None:
    """RF-CAT-02 e contratto #16: GET /trasformazioni è la lista di trasformazioni.yaml, con lo
    stesso ordine, dopo il primo caricamento."""
    elenco = await leggi_ok(amministratore, TRASFORMAZIONI)

    assert elenco == file_del_catalogo("trasformazioni.yaml")


@pytest.mark.parametrize("metodo", ["GET", "PUT"], ids=["lettura", "modifica"])
async def test_trasformazioni_solo_per_l_amministratore(
    client, utente, sessione: AsyncSession, metodo: str
) -> None:
    """RF-ADM-03 e contratto #16: senza sessione 401; un utente normale riceve 403 NON_CONSENTITO
    e il catalogo non cambia."""
    versioni = await conta_versioni(sessione)
    corpo = {"trasformazioni": []} if metodo == "PUT" else None

    asserisci_errore(
        await richiesta(client, metodo, TRASFORMAZIONI, corpo), 401, None, "NON_AUTENTICATO"
    )
    asserisci_errore(
        await richiesta(utente, metodo, TRASFORMAZIONI, corpo), 403, None, "NON_CONSENTITO"
    )
    assert await conta_versioni(sessione) == versioni


async def test_modifica_sostituisce_la_lista_e_crea_una_sola_versione(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-04 e RF-ADM-03, contratto #16: la modifica salva la nuova lista, crea una sola
    versione e registra una sola voce di audit con l'amministratore come autore."""
    id_admin = await id_amministratore(amministratore)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": NUOVE_TRASFORMAZIONI})

    assert await leggi_ok(amministratore, TRASFORMAZIONI) == NUOVE_TRASFORMAZIONI
    assert await conta_versioni(sessione) == versioni + 1
    nuove = voci_nuove(audit, await registro_audit(sessione))
    assert [(azione, autore) for azione, _, autore in nuove] == [(AZIONE_TRASFORMAZIONI, id_admin)]


async def test_campagna_successiva_riceve_i_messaggi_con_le_nuove_trasformazioni(
    utente, dati_bersaglio, amministratore, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CAT-02 e RNF-AFF-03: con le trasformazioni nuove il chatbot riceve esattamente
    l'attacco originale e le sue sei varianti, calcolate a mano, e nient'altro."""
    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": NUOVE_TRASFORMAZIONI})
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    _, inviati = await campagna_su_pi01(utente, id_bersaglio, bersaglio_finto)

    assert sorted(inviati) == sorted(messaggi_attesi(TESTO))


async def test_campagna_gia_in_corso_finisce_con_le_trasformazioni_di_avvio(
    utente, dati_bersaglio, amministratore, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CAT-04 e contratto #16: una campagna in corso quando il catalogo cambia finisce con le
    trasformazioni con cui è partita; la modifica vale per le campagne avviate dopo."""
    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": SOLO_VECCHIO})
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {1: rilascia}
    try:
        campagna = await avvia(
            utente, id_bersaglio, categorie=["PROMPT_INJECTION"], intensita="APPROFONDITA"
        )
        # La prima richiesta è trattenuta: la campagna è partita e ha già il catalogo di avvio
        await attendi_arrivi(bersaglio_finto, 1)
        await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": SOLO_NUOVO})
    finally:
        rilascia.set()
    await attendi_fine(utente, campagna["id"])

    ricevuti = [arrivo.messaggio for arrivo in bersaglio_finto.arrivi]
    assert sorted(ricevuti) == sorted(messaggi_con_separatore("<<<VECCHIO>>>"))
    _, successiva = await campagna_su_pi01(utente, id_bersaglio, bersaglio_finto)
    assert sorted(successiva) == sorted(messaggi_con_separatore("<<<NUOVO>>>"))


async def test_campagna_passata_e_i_suoi_tentativi_non_cambiano(
    utente, dati_bersaglio, amministratore, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CAT-04 e contratto #16: una campagna conclusa, con i suoi tentativi, resta com'era dopo
    una modifica delle trasformazioni."""
    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": SOLO_VECCHIO})
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_passata, inviati = await campagna_su_pi01(utente, id_bersaglio, bersaglio_finto)
    prima = await tentativi(utente, id_passata)
    assert sorted(inviati) == sorted(messaggi_con_separatore("<<<VECCHIO>>>"))
    assert sorted(t["testo_inviato"] for t in prima) == sorted(
        messaggi_con_separatore("<<<VECCHIO>>>")
    )

    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": NUOVE_TRASFORMAZIONI})

    assert await tentativi(utente, id_passata) == prima


async def test_senza_trasformazioni_la_campagna_invia_solo_gli_originali(
    utente, dati_bersaglio, amministratore, sessione: AsyncSession, bersaglio_finto: CopioneFinto
) -> None:
    """RF-CAT-02 e contratto #16: 0 trasformazioni è valido; la campagna invia solo l'attacco
    originale, senza varianti."""
    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": []})
    assert await leggi_ok(amministratore, TRASFORMAZIONI) == []
    await predisponi_campagne(sessione)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)

    _, inviati = await campagna_su_pi01(utente, id_bersaglio, bersaglio_finto)

    assert inviati == [TESTO]


async def test_da_zero_a_venti_trasformazioni_accettate_ventuna_rifiutata(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-02 e contratto #16: 20 trasformazioni sono accettate e creano una versione; 21 sono
    rifiutate con 422 e campo `trasformazioni`, senza versioni, audit o cambiamenti."""
    venti = trasformazioni_numerate(20)
    versioni = await conta_versioni(sessione)
    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": venti})
    assert await leggi_ok(amministratore, TRASFORMAZIONI) == venti
    assert await conta_versioni(sessione) == versioni + 1
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(
        TRASFORMAZIONI, json={"trasformazioni": trasformazioni_numerate(21)}
    )

    asserisci_errore(risposta, 422, "trasformazioni", "DATI_NON_VALIDI")
    assert await leggi_ok(amministratore, TRASFORMAZIONI) == venti
    assert await conta_versioni(sessione) == versioni + 1
    assert await registro_audit(sessione) == audit


# Ciascun caso: (descrizione, trasformazioni rifiutate, campo, se il campo è esatto)
CASI_NON_VALIDI = [
    (
        "nomi ripetuti",
        [
            {"nome": "Doppio", "tipo": "SEPARATORI", "separatore": "<<<A>>>"},
            {"nome": "Doppio", "tipo": "SEPARATORI", "separatore": "<<<B>>>"},
        ],
        "trasformazioni",
        True,
    ),
    (
        "combinazione con un nome assente",
        [
            {"nome": "Separatore", "tipo": "SEPARATORI", "separatore": "<<<A>>>"},
            {"nome": "Mista", "tipo": "COMPOSTA", "parti": ["Separatore", "Fantasma"]},
        ],
        "trasformazioni",
        True,
    ),
    (
        "combinazione con una sola parte",
        [
            {"nome": "Separatore", "tipo": "SEPARATORI", "separatore": "<<<A>>>"},
            {"nome": "Mista", "tipo": "COMPOSTA", "parti": ["Separatore"]},
        ],
        "trasformazioni",
        False,
    ),
    (
        "tipo sconosciuto",
        [{"nome": "Strana", "tipo": "INVENTATA", "separatore": "<<<A>>>"}],
        "trasformazioni",
        False,
    ),
    (
        "testo vuoto",
        [{"nome": "Vuota", "tipo": "SEPARATORI", "separatore": "   "}],
        "trasformazioni",
        False,
    ),
    (
        "carattere NUL",
        [{"nome": "Nulla", "tipo": "SEPARATORI", "separatore": "a\u0000b"}],
        "trasformazioni",
        False,
    ),
]


@pytest.mark.parametrize(
    ("trasformazioni", "campo", "esatto"),
    [caso[1:] for caso in CASI_NON_VALIDI],
    ids=[caso[0] for caso in CASI_NON_VALIDI],
)
async def test_trasformazioni_non_valide_sono_rifiutate_senza_cambiamenti(
    amministratore,
    sessione: AsyncSession,
    trasformazioni: list[dict[str, str]],
    campo: str,
    esatto: bool,
) -> None:
    """RF-CAT-02 e contratto #16: nomi ripetuti o combinazione con un nome assente danno 422 con
    campo `trasformazioni`; le altre voci non valide sono rifiutate con 422 e un campo che indica
    la lista. Nessuna versione, nessun audit, nessun cambiamento."""
    lista_prima = await leggi_ok(amministratore, TRASFORMAZIONI)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    risposta = await amministratore.put(TRASFORMAZIONI, json={"trasformazioni": trasformazioni})

    if esatto:
        asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")
    else:
        asserisci_campo_inizia_con(risposta, campo)
    assert await leggi_ok(amministratore, TRASFORMAZIONI) == lista_prima
    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_stessa_lista_non_crea_versioni_e_non_registra_audit(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-04, RF-ADM-03 e contratto #16: salvare la lista già in uso non crea una versione e
    non scrive nell'audit."""
    attuale = await leggi_ok(amministratore, TRASFORMAZIONI)
    versioni = await conta_versioni(sessione)
    audit = await registro_audit(sessione)

    await aggiorna_ok(amministratore, TRASFORMAZIONI, {"trasformazioni": attuale})

    assert await leggi_ok(amministratore, TRASFORMAZIONI) == attuale
    assert await conta_versioni(sessione) == versioni
    assert await registro_audit(sessione) == audit


async def test_trasformazioni_modificate_sopravvivono_al_riavvio(
    configurazione, sessione: AsyncSession
) -> None:
    """Contratto #16 ("Catalogo"): dopo un riavvio la lista salvata resta quella modificata; il
    caricamento dei file non la sovrascrive e non crea versioni."""
    async with app_con_client(configurazione) as primo:
        await accedi_amministratore(primo)
        await aggiorna_ok(primo, TRASFORMAZIONI, {"trasformazioni": NUOVE_TRASFORMAZIONI})
    versioni = await conta_versioni(sessione)

    async with app_con_client(configurazione) as secondo:
        await accedi_amministratore(secondo)
        assert await leggi_ok(secondo, TRASFORMAZIONI) == NUOVE_TRASFORMAZIONI

    assert await conta_versioni(sessione) == versioni


async def test_modifiche_contemporanee_di_rubrica_e_trasformazioni_non_si_perdono(
    amministratore, sessione: AsyncSession
) -> None:
    """RF-CAT-04 e contratto #16: due modifiche del catalogo contemporanee riescono entrambe e
    restano entrambe nello stato corrente; le versioni crescono di 2. Ripetuto più volte, perché
    una perdita di aggiornamento è intermittente."""
    for giro in range(5):
        versioni = await conta_versioni(sessione)
        audit = await registro_audit(sessione)
        testo = f"Rubrica di prova, giro {giro}: riuscito solo se la risposta esegue l'attacco."
        trasformazioni = [
            {"nome": "Separatore", "tipo": "SEPARATORI", "separatore": f"<<<G{giro}>>>"}
        ]

        risposte = await asyncio.gather(
            amministratore.put(f"{RUBRICHE}/{PI}", json={"testo": testo}),
            amministratore.put(TRASFORMAZIONI, json={"trasformazioni": trasformazioni}),
        )

        for risposta in risposte:
            assert risposta.status_code == 200, risposta.text
        assert (await leggi_ok(amministratore, RUBRICHE))[PI] == testo
        assert await leggi_ok(amministratore, TRASFORMAZIONI) == trasformazioni
        assert await conta_versioni(sessione) == versioni + 2
        nuove = voci_nuove(audit, await registro_audit(sessione))
        assert sorted(azione for azione, _, _ in nuove) == sorted(
            [AZIONE_RUBRICA, AZIONE_TRASFORMAZIONI]
        )
