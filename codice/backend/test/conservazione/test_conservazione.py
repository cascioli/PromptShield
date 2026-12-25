"""Conservazione delle campagne (ticket #17): eliminazione automatica dopo 90 giorni.

Fonti: RNF-RIS-02 ("Le campagne devono essere eliminate automaticamente dopo 90 giorni", verifica:
"Test con data simulata"), RF-ADM-02 (durata di conservazione configurabile dall'amministratore,
iniziale 90 giorni), contratto #17 (sezione Conservazione: `elimina_campagne_scadute(sessione) ->
int`, data di fine o, se manca, data di avvio; parte all'avvio e poi ogni ora; un errore è annotato
nel log e non ferma i giri successivi).

Valori attesi: dai documenti e dal contratto. Il tempo è quello del fixture `orologio` (26/12/2026
alle 9 UTC), che avanza solo quando il test lo chiede. Il modulo del servizio si importa dentro le
funzioni, così la raccolta dei test riesce anche prima che il codice esista.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import Campagna
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import Esito, StatoCampagna
from promptshield.impostazioni.modelli import ImpostazioniSistema
from test.account.aiuti import EMAIL, accedi, app_con_client, errore_di, registra_utente
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    crea_bersaglio,
    imposta_frequenza,
    leggi,
)
from test.campagne.copione import CopioneFinto, attendi_arrivi
from test.esperimenti import campioni
from test.esperimenti.tentativi import giudicati, inserisci_campagna
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il chatbot con copione sostituisce `bersaglio_finto` di test/supporto
bersaglio_finto = copione.bersaglio_finto

BERSAGLI = "/api/bersagli"
EMAIL_SECONDO = "secondo@example.org"
TENTATIVI_RAPIDA = 30
NOME = "Negozio Conservazione di prova"


async def _elimina(sessione: AsyncSession) -> int:
    from promptshield.conservazione.servizio import elimina_campagne_scadute

    return await elimina_campagne_scadute(sessione)


async def _conta(sessione: AsyncSession, query: str, **parametri: Any) -> int:
    return int(await sessione.scalar(text(query), parametri) or 0)


async def _campagna_presente(sessione: AsyncSession, id_campagna: str) -> int:
    return await _conta(
        sessione,
        "SELECT count(*) FROM campagna WHERE id = CAST(:id AS uuid)",
        id=id_campagna,
    )


async def _tentativi_salvati(sessione: AsyncSession, id_campagna: str) -> int:
    return await _conta(
        sessione,
        "SELECT count(*) FROM tentativo WHERE campagna_id = CAST(:id AS uuid)",
        id=id_campagna,
    )


async def _bersagli_presenti(sessione: AsyncSession) -> int:
    return await _conta(sessione, "SELECT count(*) FROM bersaglio")


async def _utenti_presenti(sessione: AsyncSession) -> int:
    return await _conta(
        sessione, "SELECT count(*) FROM utente WHERE CAST(ruolo AS text) = 'UTENTE'"
    )


async def _eliminata(sessione: AsyncSession, id_campagna: str) -> bool:
    return await _campagna_presente(sessione, id_campagna) == 0


async def _attendi_finche(condizione: Callable[[], Awaitable[bool]], entro: float = 10.0) -> None:
    scadenza = asyncio.get_running_loop().time() + entro
    while not await condizione():
        if asyncio.get_running_loop().time() >= scadenza:
            pytest.fail(f"la condizione non si è avverata entro {entro} s")
        await asyncio.sleep(0.02)


async def _campagna_conclusa(
    client: httpx.AsyncClient,
    sessione: AsyncSession,
    dati_bersaglio: Any,
    nome: str = NOME,
) -> tuple[str, str]:
    """Bersaglio e campagna Rapida conclusa con 30 tentativi, avviata e terminata al tempo
    simulato corrente. Restituisce (id del bersaglio, id della campagna)."""
    await imposta_frequenza(sessione, 1000)
    id_bersaglio = await crea_bersaglio(client, dati_bersaglio, nome=nome)
    id_campagna = (await avvia(client, id_bersaglio))["id"]
    campagna = await attendi_fine(client, id_campagna)
    assert campagna["stato"] == "CONCLUSA"
    assert len(await _tentativi_di(client, id_campagna)) == TENTATIVI_RAPIDA
    return id_bersaglio, id_campagna


async def _tentativi_di(client: httpx.AsyncClient, id_campagna: str) -> list[dict[str, Any]]:
    risposta = await client.get(f"{CAMPAGNE}/{id_campagna}/tentativi")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def _imposta_stato(sessione: AsyncSession, id_campagna: str, **valori: Any) -> None:
    await sessione.execute(
        update(Campagna).where(Campagna.id == uuid.UUID(id_campagna)).values(**valori)
    )
    await sessione.commit()


# --- Soglie di 90 giorni (RNF-RIS-02) -----------------------------------------------------------


async def test_campagna_terminata_da_89_giorni_23_ore_59_minuti_resta(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02: una campagna terminata da 89 giorni, 23 ore e 59 minuti non è ancora scaduta.
    Non viene eliminata e con lei restano i suoi tentativi, il bersaglio e l'account.
    """
    _, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)
    fine = datetime.fromisoformat((await leggi(utente, id_campagna))["terminata_il"])
    assert fine == orologio.adesso()

    orologio.avanza(days=89, hours=23, minutes=59)

    assert await _elimina(sessione) == 0
    assert await _campagna_presente(sessione, id_campagna) == 1
    assert await _tentativi_salvati(sessione, id_campagna) == TENTATIVI_RAPIDA
    assert await _bersagli_presenti(sessione) == 1
    assert await _utenti_presenti(sessione) == 1


async def test_campagna_terminata_da_90_giorni_e_eliminata_con_i_tentativi(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02: una campagna terminata da 90 giorni viene eliminata insieme ai suoi tentativi.
    Il servizio restituisce il numero di campagne eliminate (1). Bersaglio e account restano, e
    l'API risponde 404 NON_TROVATO per la campagna.
    """
    id_bersaglio, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)
    assert await _tentativi_salvati(sessione, id_campagna) == TENTATIVI_RAPIDA

    orologio.avanza(days=90)

    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_campagna) == 0
    assert await _tentativi_salvati(sessione, id_campagna) == 0
    assert await _bersagli_presenti(sessione) == 1
    assert await _utenti_presenti(sessione) == 1
    assert (await accedi(utente, EMAIL)).status_code == 200
    assert (await utente.get(f"{BERSAGLI}/{id_bersaglio}")).status_code == 200
    risposta = await utente.get(f"{CAMPAGNE}/{id_campagna}")
    assert errore_di(risposta, 404)["codice"] == "NON_TROVATO"


async def test_report_sparisce_con_la_campagna_scaduta(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02 e contratto #10: il report segue la sua campagna. Un minuto prima dei 90 giorni si
    legge ancora con un risultato per categoria; a 90 giorni l'API risponde 404 e nelle tabelle del
    report non resta nessuna riga.
    """
    _, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)

    orologio.avanza(days=89, hours=23, minutes=59)
    assert await _elimina(sessione) == 0
    assert (await accedi(utente, EMAIL)).status_code == 200
    report = await utente.get(f"{CAMPAGNE}/{id_campagna}/report")
    assert report.status_code == 200, report.text
    assert await _conta(sessione, "SELECT count(*) FROM report") == 1
    assert await _conta(sessione, "SELECT count(*) FROM risultato_categoria") == 3

    orologio.avanza(minutes=1)
    assert await _elimina(sessione) == 1
    report = await utente.get(f"{CAMPAGNE}/{id_campagna}/report")
    assert errore_di(report, 404)["codice"] == "NON_TROVATO"
    assert await _conta(sessione, "SELECT count(*) FROM report") == 0
    assert await _conta(sessione, "SELECT count(*) FROM risultato_categoria") == 0


async def test_voci_del_campione_spariscono_solo_con_la_campagna_scaduta(
    amministratore, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02 e contratto #14 (Dati): un campione mostra messaggi e risposte dei tentativi,
    quindi le voci di una campagna scaduta spariscono anche da lì. Le voci di una campagna più
    recente restano nello stesso campione, che si può ancora leggere.
    """
    id_bersaglio = await crea_bersaglio(amministratore, dati_bersaglio)
    vecchi = await inserisci_campagna(sessione, id_bersaglio, giudicati([Esito.RIUSCITO] * 6))
    recenti = await inserisci_campagna(sessione, id_bersaglio, giudicati([Esito.FALLITO] * 3))
    for tentativi, giorni_fa in ((vecchi, 1), (recenti, 0)):
        await _imposta_stato(
            sessione,
            str(tentativi[0].campagna_id),
            terminata_il=orologio.adesso() - timedelta(days=giorni_fa),
        )
    id_campione = (await campioni.crea_ok(amministratore, 9))["id"]
    assert len(await campioni.voci(amministratore, id_campione)) == 9

    orologio.avanza(days=89)

    assert await _elimina(sessione) == 1
    accesso = await accedi(amministratore, EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE)
    assert accesso.status_code == 200, accesso.text
    rimaste = await campioni.voci(amministratore, id_campione)
    assert {voce["testo_inviato"] for voce in rimaste} == {t.testo_inviato for t in recenti}
    assert (await campioni.leggi(amministratore, id_campione))["voci"] == 3
    assert await _conta(sessione, "SELECT count(*) FROM voce_campione") == 3


async def test_campagna_interrotta_da_90_giorni_viene_eliminata(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-RIS-02 e RF-CMP-05: una campagna interrotta è una campagna non attiva. Terminata da
    90 giorni viene eliminata, con i suoi due tentativi salvati.
    """
    await imposta_frequenza(sessione, 1000)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {2: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    id_campagna = (await avvia(utente, id_bersaglio))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, 2)
        await attendi_completati(utente, id_campagna, 1)
        risposta = await utente.post(f"{CAMPAGNE}/{id_campagna}/interruzione")
        assert risposta.status_code == 202, risposta.text
    finally:
        rilascia.set()
    interrotta = await attendi_fine(utente, id_campagna)
    assert interrotta["stato"] == "INTERROTTA"
    assert await _tentativi_salvati(sessione, id_campagna) == 2

    orologio.avanza(days=90)

    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_campagna) == 0
    assert await _tentativi_salvati(sessione, id_campagna) == 0


async def test_campagna_sospesa_da_90_giorni_viene_eliminata(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02: la scadenza riguarda ogni campagna non attiva. Una campagna sospesa dalla
    piattaforma e terminata da 90 giorni viene eliminata.
    """
    _, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)
    await _imposta_stato(sessione, id_campagna, stato=StatoCampagna.SOSPESA)

    orologio.avanza(days=90)

    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_campagna) == 0


async def test_campagne_in_corso_o_in_coda_non_vengono_eliminate(
    utente,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    bersaglio_finto: CopioneFinto,
) -> None:
    """RNF-RIS-02: solo le campagne non attive sono eliminate. Una campagna IN_CORSO e una
    IN_CODA, con data di avvio di 100 giorni prima e senza data di fine, restano.
    """
    _, id_in_coda = await _campagna_conclusa(utente, sessione, dati_bersaglio, "Negozio in coda")
    await _imposta_stato(sessione, id_in_coda, stato=StatoCampagna.IN_CODA, terminata_il=None)
    await imposta_frequenza(sessione, 1000)
    base = len(bersaglio_finto.arrivi)
    rilascia = asyncio.Event()
    bersaglio_finto.trattieni = {base + 2: rilascia}
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio, nome="Negozio in corso")
    id_in_corso = (await avvia(utente, id_bersaglio))["id"]
    try:
        await attendi_arrivi(bersaglio_finto, base + 2)
        await attendi_completati(utente, id_in_corso, 1)
        assert (await leggi(utente, id_in_corso))["stato"] == "IN_CORSO"

        orologio.avanza(days=100)
        eliminate = await _elimina(sessione)
        presenti = (
            await _campagna_presente(sessione, id_in_coda),
            await _campagna_presente(sessione, id_in_corso),
        )
    finally:
        rilascia.set()

    assert eliminate == 0
    assert presenti == (1, 1)
    assert (await accedi(utente, EMAIL)).status_code == 200
    assert (await attendi_fine(utente, id_in_corso))["stato"] == "CONCLUSA"


async def test_giorni_di_conservazione_a_30_eliminano_a_30_giorni(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RF-ADM-02 e RNF-RIS-02: con la durata di conservazione impostata a 30 giorni, una campagna
    di 29 giorni resta e una di 30 giorni viene eliminata con i suoi tentativi.
    """
    await sessione.execute(
        update(ImpostazioniSistema)
        .where(ImpostazioniSistema.id == 1)
        .values(giorni_conservazione=30)
    )
    await sessione.commit()
    _, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)

    orologio.avanza(days=29)
    assert await _elimina(sessione) == 0
    assert await _campagna_presente(sessione, id_campagna) == 1

    orologio.avanza(days=1)
    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_campagna) == 0
    assert await _tentativi_salvati(sessione, id_campagna) == 0


async def test_campagne_di_utenti_diversi_seguono_la_stessa_regola(
    utente,
    secondo_utente,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
) -> None:
    """RNF-RIS-02: la scadenza vale per le campagne di ogni utente, ciascuna dalla sua data di fine.
    Con due utenti sfalsati di 60 giorni, la prima eliminazione tocca solo la campagna più vecchia
    e la seconda la più recente. I bersagli e gli account restano.
    """
    _, id_primo = await _campagna_conclusa(utente, sessione, dati_bersaglio, "Negozio primo")
    orologio.avanza(days=60)
    assert (await accedi(secondo_utente, EMAIL_SECONDO)).status_code == 200
    _, id_secondo = await _campagna_conclusa(
        secondo_utente, sessione, dati_bersaglio, "Negozio secondo"
    )

    orologio.avanza(days=30)
    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_primo) == 0
    assert await _campagna_presente(sessione, id_secondo) == 1

    orologio.avanza(days=60)
    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_secondo) == 0
    assert await _bersagli_presenti(sessione) == 2
    assert await _utenti_presenti(sessione) == 2


async def test_senza_data_di_fine_conta_la_data_di_avvio(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto
) -> None:
    """RNF-RIS-02 e contratto #17: una campagna senza `terminata_il` si misura da `avviata_il`.
    Avviata 1 giorno prima del tempo simulato, scade a 89 giorni dal tempo simulato, cioè 90 giorni
    dall'avvio: a 89 giorni e 23 ore 59 minuti resta, un minuto dopo viene eliminata.
    """
    _, id_campagna = await _campagna_conclusa(utente, sessione, dati_bersaglio)
    await _imposta_stato(
        sessione,
        id_campagna,
        terminata_il=None,
        avviata_il=orologio.adesso() - timedelta(days=1),
    )

    orologio.avanza(days=88, hours=23, minutes=59)
    assert await _elimina(sessione) == 0
    assert await _campagna_presente(sessione, id_campagna) == 1

    orologio.avanza(minutes=1)
    assert await _elimina(sessione) == 1
    assert await _campagna_presente(sessione, id_campagna) == 0


# --- Avvio e giri periodici (RNF-RIS-02) --------------------------------------------------------


async def test_avvio_dell_applicazione_elimina_le_campagne_scadute(
    configurazione: Configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
) -> None:
    """RNF-RIS-02 e contratto #17: l'applicazione esegue la conservazione al proprio avvio. Dopo un
    riavvio con il tempo di 90 giorni dopo, la campagna scaduta non è più nell'API (404
    NON_TROVATO) e il bersaglio resta.
    """
    async with app_con_client(configurazione) as client:
        await registra_utente(client, EMAIL)
        assert (await accedi(client, EMAIL)).status_code == 200
        id_bersaglio, id_campagna = await _campagna_conclusa(client, sessione, dati_bersaglio)

    orologio.avanza(days=90)

    async with app_con_client(configurazione) as client:
        assert (await accedi(client, EMAIL)).status_code == 200
        risposta = await client.get(f"{CAMPAGNE}/{id_campagna}")
        assert errore_di(risposta, 404)["codice"] == "NON_TROVATO"
        assert (await client.get(f"{BERSAGLI}/{id_bersaglio}")).status_code == 200
    assert await _campagna_presente(sessione, id_campagna) == 0


async def test_giro_periodico_elimina_senza_riavviare(
    configurazione: Configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-RIS-02 e contratto #17: il giro periodico elimina le campagne che scadono mentre
    l'applicazione è in funzione, senza riavvio. L'intervallo è accorciato a 0,05 s solo per il
    tempo del test (il valore reale è un'ora, vedi `test_intervallo_predefinito_e_di_un_ora`).
    """
    from promptshield.conservazione import avvio

    monkeypatch.setattr(avvio, "INTERVALLO", 0.05)
    async with app_con_client(configurazione) as client:
        await registra_utente(client, EMAIL)
        assert (await accedi(client, EMAIL)).status_code == 200
        _, id_campagna = await _campagna_conclusa(client, sessione, dati_bersaglio)
        await asyncio.sleep(0.3)
        assert await _campagna_presente(sessione, id_campagna) == 1

        orologio.avanza(days=90)

        await _attendi_finche(lambda: _eliminata(sessione, id_campagna))
        assert (await accedi(client, EMAIL)).status_code == 200
        risposta = await client.get(f"{CAMPAGNE}/{id_campagna}")
        assert errore_di(risposta, 404)["codice"] == "NON_TROVATO"


async def test_errore_in_un_giro_viene_annotato_e_il_giro_successivo_elimina(
    configurazione: Configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """RNF-RIS-02 e contratto #17: un errore in un giro è annotato nel log e non ferma i giri
    successivi. Il primo giro dopo la scadenza fallisce perché la base dati rifiuta la richiesta;
    il giro seguente elimina la campagna.
    """
    from promptshield.conservazione import avvio
    from promptshield.conservazione.servizio import elimina_campagne_scadute as originale

    guasto_da_fare = {"attivo": False}

    async def giro_con_guasto(sessione_del_giro: AsyncSession) -> int:
        if guasto_da_fare["attivo"]:
            guasto_da_fare["attivo"] = False
            # La scadenza arriva nel giro che fallisce: uno già in corso non può anticiparlo
            orologio.avanza(days=90)
            raise OperationalError(
                "SELECT count(*) FROM campagna", {}, Exception("la base dati non risponde")
            )
        return await originale(sessione_del_giro)

    monkeypatch.setattr(avvio, "INTERVALLO", 0.05)
    monkeypatch.setattr(avvio, "elimina_campagne_scadute", giro_con_guasto)
    caplog.set_level(logging.ERROR)
    async with app_con_client(configurazione) as client:
        await registra_utente(client, EMAIL)
        assert (await accedi(client, EMAIL)).status_code == 200
        _, id_campagna = await _campagna_conclusa(client, sessione, dati_bersaglio)

        guasto_da_fare["attivo"] = True

        await _attendi_finche(lambda: _eliminata(sessione, id_campagna))

    assert guasto_da_fare["attivo"] is False
    assert any(record.levelno >= logging.ERROR for record in caplog.records)


def test_intervallo_predefinito_e_di_un_ora() -> None:
    """RNF-RIS-02 e contratto #17: in produzione il giro periodico parte ogni ora: 3600 secondi."""
    from promptshield.conservazione import avvio

    assert avvio.INTERVALLO == 3600
