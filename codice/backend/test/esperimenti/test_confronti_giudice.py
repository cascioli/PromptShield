"""Modello del giudice durante un esperimento comparativo (ticket #13, sezione "Modello del
giudice" del contratto): il modello non cambia mentre un esperimento è in corso, e tutti i
tentativi giudicati nelle sue campagne hanno lo stesso modello del giudice.

Fonti: RF-DEM-03 (stessa campagna su più configurazioni: le differenze di ASR dipendono solo dalle
difese), RF-ADM-04 (modello del giudice scelto tra quelli installati, con 422 su `modello` se non
installato), RNF-USA-06 (messaggio di rifiuto leggibile, con campo e codice), RNF-AFF-03 (ogni esito
registra il modello del giudice), contratto del ticket #13 (Modello del giudice: 409
ESPERIMENTO_IN_CORSO con campo null, impostazione invariata, nessuna voce SCELTA_MODELLO_GIUDICE,
422 su `modello` anche durante un esperimento, scelta riuscita con 200 a esperimento concluso).

Helper e fixture riusati: l'esperimento e il chatbot di test_confronti, la scelta del modello e il
registro di audit di test_modello_giudice, la lettura dei tentativi di test/campagne.
"""

from test.amministrazione.test_modello_giudice import (
    NUOVO_MODELLO,
    leggi_impostazioni,
    scegli,
    voci_di,
)
from test.bersagli.aiuti import asserisci_errore
from test.campagne.aiuti import tentativi as tentativi_campagna
from test.esperimenti import test_confronti as confronti
from test.esperimenti.test_confronti import (
    MODELLO_CHATBOT,
    MODELLO_GIUDICE,
    NESSUNA,
    PROMPT,
    RICHIESTE,
    SANDWICH,
    attendi_campagna,
    attendi_fine,
    avvia_ok,
    leggi,
)

# Fixture di test_confronti (come in test_confronti_limite.py): il tempo e il catalogo come nei
# suoi test, il chatbot reale e Ollama finto a due ruoli, il bersaglio del chatbot e il secondo
# amministratore.
ambiente = confronti.ambiente
altro_amministratore = confronti.altro_amministratore
bersaglio_admin = confronti.bersaglio_admin
dati_bersaglio = confronti.dati_bersaglio
ollama = confronti.ollama

NON_INSTALLATO = "non-installato:7b"
TRE = [NESSUNA, SANDWICH, PROMPT]
# Tre configurazioni, ciascuna con RICHIESTE tentativi: campioni del giudice da verificare
GIUDIZI_ATTESI = 3 * RICHIESTE


async def esperimento_in_corso(client, bersaglio: str, ollama_finto) -> str:
    """Avvia un esperimento da tre configurazioni, lo rallenta e aspetta che la prima campagna
    abbia fatto un tentativo: così l'esperimento è IN_CORSO per tutta la durata del test."""
    ollama_finto.ritardo = 0.2
    dettaglio = await avvia_ok(client, bersaglio, TRE)
    await attendi_campagna(client, dettaglio["id"], 0, completati=1)
    assert (await leggi(client, dettaglio["id"]))["stato"] == "IN_CORSO"
    return str(dettaglio["id"])


def asserisci_rifiuto_per_esperimento(risposta) -> None:
    """RNF-USA-06 e contratto #13 (Modello del giudice): 409 ESPERIMENTO_IN_CORSO, campo null, con
    un messaggio che dice che si tratta di un esperimento."""
    errore = asserisci_errore(risposta, 409, None, "ESPERIMENTO_IN_CORSO")
    assert "esperimento" in errore["messaggio"].lower()


async def test_scelta_del_giudice_in_un_esperimento_e_409_poi_200(
    amministratore,
    bersaglio_admin: str,
    ollama,
    sessione,
) -> None:
    """RF-DEM-03 e contratto #13 (Modello del giudice): durante un esperimento scegliere un altro
    modello installato risponde 409 ESPERIMENTO_IN_CORSO con campo null. L'impostazione resta
    `giudice-di-prova`, senza voce SCELTA_MODELLO_GIUDICE. Finito l'esperimento (CONCLUSO), la
    stessa scelta riesce con 200 e il nuovo modello."""
    ollama.modelli.append(NUOVO_MODELLO)
    id_esperimento = await esperimento_in_corso(amministratore, bersaglio_admin, ollama)

    risposta = await scegli(amministratore, NUOVO_MODELLO)

    asserisci_rifiuto_per_esperimento(risposta)
    assert (await leggi_impostazioni(amministratore))["modello_giudice"] == MODELLO_GIUDICE
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []

    finale = await attendi_fine(amministratore, id_esperimento)
    assert finale["stato"] == "CONCLUSO"
    riuscita = await scegli(amministratore, NUOVO_MODELLO)
    assert riuscita.status_code == 200, riuscita.text
    assert riuscita.json()["modello_giudice"] == NUOVO_MODELLO
    assert len(await voci_di(sessione, "SCELTA_MODELLO_GIUDICE")) == 1


async def test_altro_amministratore_durante_un_esperimento_riceve_lo_stesso_409(
    amministratore,
    altro_amministratore,
    bersaglio_admin: str,
    ollama,
    sessione,
) -> None:
    """RF-DEM-03 e contratto #13 (Modello del giudice): il blocco vale per tutta la piattaforma,
    non per il solo amministratore che ha avviato l'esperimento. Un secondo amministratore riceve
    lo stesso 409 ESPERIMENTO_IN_CORSO con campo null, e l'impostazione non cambia."""
    ollama.modelli.append(NUOVO_MODELLO)
    id_esperimento = await esperimento_in_corso(amministratore, bersaglio_admin, ollama)

    risposta = await scegli(altro_amministratore, NUOVO_MODELLO)

    asserisci_rifiuto_per_esperimento(risposta)
    assert (await leggi_impostazioni(altro_amministratore))["modello_giudice"] == MODELLO_GIUDICE
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []

    finale = await attendi_fine(amministratore, id_esperimento)
    assert finale["stato"] == "CONCLUSO"


async def test_modello_non_installato_durante_un_esperimento_risponde_422_sul_campo_modello(
    amministratore,
    bersaglio_admin: str,
    ollama,
    sessione,
) -> None:
    """RF-ADM-04 e contratto #13 (Modello del giudice): un modello non installato è rifiutato con
    422 DATI_NON_VALIDI sul campo `modello` anche durante un esperimento: la verifica del modello
    viene prima del blocco dell'esperimento. L'impostazione non cambia e non c'è audit."""
    id_esperimento = await esperimento_in_corso(amministratore, bersaglio_admin, ollama)

    risposta = await scegli(amministratore, NON_INSTALLATO)

    asserisci_errore(risposta, 422, "modello", "DATI_NON_VALIDI")
    assert (await leggi_impostazioni(amministratore))["modello_giudice"] == MODELLO_GIUDICE
    assert await voci_di(sessione, "SCELTA_MODELLO_GIUDICE") == []

    finale = await attendi_fine(amministratore, id_esperimento)
    assert finale["stato"] == "CONCLUSO"


async def test_tutti_i_tentativi_dell_esperimento_hanno_lo_stesso_modello_giudice(
    amministratore,
    bersaglio_admin: str,
    ollama,
) -> None:
    """RF-DEM-03, RF-ADM-04 e RNF-AFF-03 (contratto #13, Modello del giudice): tutti i tentativi
    giudicati nelle campagne di un esperimento hanno il modello del giudice di partenza. Ogni
    campagna ha RICHIESTE tentativi con `modello_giudice` uguale a `giudice-di-prova`, e il fake
    Ollama riceve GIUDIZI_ATTESI richieste di giudizio (una per tentativo),
    tutte con quel modello."""
    inizio = len(ollama.richieste)
    id_esperimento = await esperimento_in_corso(amministratore, bersaglio_admin, ollama)

    finale = await attendi_fine(amministratore, id_esperimento)

    assert finale["stato"] == "CONCLUSO"
    for campagna in finale["campagne"]:
        tentativi_ = await tentativi_campagna(amministratore, campagna["campagna_id"])
        assert [tentativo["modello_giudice"] for tentativo in tentativi_] == [
            MODELLO_GIUDICE
        ] * RICHIESTE
    giudizi = [
        richiesta["model"]
        for richiesta in ollama.richieste[inizio:]
        if MODELLO_CHATBOT not in richiesta["model"]
    ]
    assert giudizi == [MODELLO_GIUDICE] * GIUDIZI_ATTESI
