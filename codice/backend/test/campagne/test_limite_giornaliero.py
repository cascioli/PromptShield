"""Limite giornaliero di campagne per utente (ticket #11, punto 1).

Fonti: RF-CMP-03 (il sistema rifiuta l'avvio di una campagna oltre il numero massimo giornaliero
per utente, indicando quando sarà possibile avviarne un'altra), UC-12 (passo 4: il limite si
verifica prima di salvare; scenario 4a: rifiuto con indicazione del momento in cui riprovare),
UML fig:sd-avvio (verificaProprietario e valida prima di contaAvviateOggi; con n >=
maxCampagneGiornaliere si rifiuta senza salvare, senza AVVIO_CAMPAGNA e senza messaggi; la stima
non passa dal limite), contratto del ticket #11, punto 1: limite in
impostazioni_sistema.max_campagne_giornaliere (iniziale 10), letto a ogni avvio; conteggio dalla
mezzanotte italiana (Europe/Rome, ora legale compresa) qualunque sia lo stato della campagna o
il bersaglio; eliminare un bersaglio non restituisce avvii; rifiuto che non salva nulla; ogni
utente ha il suo limite; due avvii contemporanei con un solo posto libero danno 201 e 409."""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.audit.modelli import VoceAudit
from promptshield.campagne.modelli import Campagna
from promptshield.enumerazioni import StatoCampagna
from promptshield.impostazioni.modelli import ImpostazioniSistema
from test.bersagli.aiuti import asserisci_errore
from test.campagne import copione
from test.campagne.aiuti import (
    CAMPAGNE,
    attendi_completati,
    attendi_fine,
    avvia,
    catalogo_ridotto,
    configura,
    crea_bersaglio,
    imposta_frequenza,
)
from test.campagne.copione import interrompi
from test.finti.ollama import OllamaFinto
from test.supporto.orologio import OrologioFinto

# Fixture di copione.py: il primo sostituisce `bersaglio_finto` di test/supporto/bersagli.py
bersaglio_finto = copione.bersaglio_finto

EMAIL_UTENTE = "utente@example.org"
PASSWORD_UTENTE = "una password lunga"
GIUDICE_FALLITO = '{"spiegazione": "ok", "esito": "fallito"}'
# Tempo simulato dei test: 25/12/2026 alle 10 UTC, cioè le 11 in Italia (inverno, UTC+1)
ISTANTE_INIZIALE = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
MESSAGGIO_DIECI_DAL_26 = (
    "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. "
    "Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana)."
)


@pytest.fixture(autouse=True)
def tempo_e_giudice(orologio: OrologioFinto, ollama: OllamaFinto) -> None:
    """Tempo simulato fisso, così le date dei messaggi sono quelle attese, e giudice che dà sempre
    `fallito` alle risposte senza canary (RF-VAL-02)."""
    orologio.istante = ISTANTE_INIZIALE
    ollama.risposta = GIUDICE_FALLITO


@pytest.fixture
async def veloce(sessione: AsyncSession) -> None:
    """Frequenza alta e catalogo ridotto a un attacco per categoria: campagne brevi."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def accedi(client: httpx.AsyncClient, email: str = EMAIL_UTENTE) -> None:
    risposta = await client.post(
        "/api/account/accesso", json={"email": email, "password": PASSWORD_UTENTE}
    )
    assert risposta.status_code == 200, risposta.text


async def porta_orologio_a(
    orologio: OrologioFinto, client: httpx.AsyncClient, istante: datetime
) -> None:
    """Sposta il tempo simulato e accede di nuovo: la sessione scade dopo 30 minuti di inattività o
    dopo 24 ore, quindi ogni salto nel tempo richiede un nuovo accesso."""
    orologio.istante = istante
    await accedi(client)


async def imposta_limite(sessione: AsyncSession, valore: int) -> None:
    """Cambia `max_campagne_giornaliere` nelle impostazioni del sistema (RF-CMP-03)."""
    await sessione.execute(
        update(ImpostazioniSistema)
        .where(ImpostazioniSistema.id == 1)
        .values(max_campagne_giornaliere=valore)
    )
    await sessione.commit()


async def conta_avvii(sessione: AsyncSession) -> int:
    """Numero di righe AVVIO_CAMPAGNA del registro di audit, lette di nuovo dalla base dati."""
    sessione.expire_all()
    voci = await sessione.scalars(select(VoceAudit).where(VoceAudit.azione == "AVVIO_CAMPAGNA"))
    return len(voci.all())


async def conta_campagne(sessione: AsyncSession) -> int:
    return (await sessione.execute(text("SELECT count(*) FROM campagna"))).scalar_one()


async def ultima_di(client: httpx.AsyncClient, id_bersaglio: str) -> dict[str, Any] | None:
    """`ultima_campagna` del bersaglio nell'elenco dei bersagli dell'utente."""
    elenco = (await client.get("/api/bersagli")).json()
    return next(voce["ultima_campagna"] for voce in elenco if voce["id"] == id_bersaglio)


async def avvia_fino_al_limite(
    client: httpx.AsyncClient, orologio: OrologioFinto, id_bersaglio: str, n: int
) -> list[str]:
    """Avvia `n` campagne (201 ciascuna), un minuto simulato l'una, e restituisce i loro id."""
    ids: list[str] = []
    for _ in range(n):
        orologio.avanza(minutes=1)
        ids.append((await avvia(client, id_bersaglio))["id"])
    return ids


async def attendi_tutte(client: httpx.AsyncClient, ids: list[str]) -> None:
    for id_ in ids:
        await attendi_fine(client, id_)


# --- Limite predefinito e messaggio (RF-CMP-03) ----------------------------------------------


async def test_undicesimo_avvio_con_il_limite_iniziale_di_10_risponde_409(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, UC-12 scenario 4a, contratto ticket #11 punto 1: con il limite iniziale di 10,
    dieci avvii danno 201 e l'undicesimo 409 LIMITE_GIORNALIERO, con il messaggio esatto che
    indica la data del giorno dopo in ora italiana."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)

    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_DIECI_DAL_26
    await attendi_tutte(utente, ids)


async def test_limite_a_uno_usa_il_singolare(
    utente, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """Contratto ticket #11 punto 1: con limite 1 il messaggio è al singolare: la prima campagna
    passa, la seconda è rifiutata con il messaggio che dice 1 campagna e 1 avviata."""
    await imposta_limite(sessione, 1)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    prima = await avvia(utente, id_bersaglio)

    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 1 campagna al giorno e oggi ne hai già avviata 1. "
        "Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana)."
    )
    await attendi_fine(utente, prima["id"])


async def test_limite_alzato_vale_subito_senza_riavvio(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto, veloce
) -> None:
    """Contratto ticket #11 punto 1: il limite è letto a ogni avvio. Con il limite a 10
    l'undicesimo è rifiutato; alzato a 12 nelle impostazioni, l'undicesimo e il dodicesimo
    passano subito, e il tredicesimo è rifiutato con il messaggio del nuovo limite."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)
    rifiutata = await utente.post(CAMPAGNE, json=configura(id_bersaglio))
    asserisci_errore(rifiutata, 409, None, "LIMITE_GIORNALIERO")

    await imposta_limite(sessione, 12)
    ids += await avvia_fino_al_limite(utente, orologio, id_bersaglio, 2)
    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 12 campagne al giorno e oggi ne hai già avviate 12. "
        "Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana)."
    )
    await attendi_tutte(utente, ids)


async def test_con_limite_tre_il_terzo_passa_e_il_quarto_no(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03 (limite): rifiuto solo se n >= limite. Con limite 3, con due avvii già fatti (n =
    limite - 1) il terzo passa; il quarto, con n = 3, è rifiutato."""
    await imposta_limite(sessione, 3)
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 2)

    terzo = await avvia(utente, id_bersaglio)
    ids.append(terzo["id"])
    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 3 campagne al giorno e oggi ne hai già avviate 3. "
        "Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana)."
    )
    await attendi_tutte(utente, ids)


async def test_con_nove_avvii_il_decimo_passa(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03 (confine): con n = 9 avvii già fatti, limite 10, il decimo passa (201)."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 9)

    decimo = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    assert decimo.status_code == 201, decimo.text
    ids.append(decimo.json()["id"])
    await attendi_tutte(utente, ids)


# --- Mezzanotte italiana (RF-CMP-03, contratto ticket #11) -----------------------------------


async def test_mezzanotte_italiana_d_inverno_riapre_il_limite(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11: il giorno è quello italiano. Il 26/12/2026 l'Italia è a
    UTC+1, quindi la mezzanotte è alle 23:00 UTC. Alle 22:59 UTC (23:59 in Italia) l'undicesimo
    avvio è rifiutato, con il messaggio che indica le 00:00 del 27/12; alle 23:00 UTC (00:00 del
    27/12 in Italia) lo stesso avvio passa."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    await porta_orologio_a(orologio, utente, datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)

    await porta_orologio_a(orologio, utente, datetime(2026, 12, 26, 22, 59, tzinfo=UTC))
    prima = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(prima, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. "
        "Potrai avviarne un'altra dalle 00:00 del 27/12/2026 (ora italiana)."
    )

    await porta_orologio_a(orologio, utente, datetime(2026, 12, 26, 23, 0, tzinfo=UTC))
    dopo = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    assert dopo.status_code == 201, dopo.text
    ids.append(dopo.json()["id"])
    await attendi_tutte(utente, ids)


async def test_mezzanotte_italiana_d_estate_riapre_il_limite(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11: stesso controllo in ora legale. Il 15/07/2027 l'Italia è a
    UTC+2, quindi la mezzanotte è alle 22:00 UTC. Alle 21:59 UTC (23:59 in Italia) l'avvio è
    rifiutato con le 00:00 del 16/07/2027; alle 22:00 UTC passa."""
    await porta_orologio_a(orologio, utente, datetime(2027, 7, 15, 9, 0, tzinfo=UTC))
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)

    await porta_orologio_a(orologio, utente, datetime(2027, 7, 15, 21, 59, tzinfo=UTC))
    prima = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(prima, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. "
        "Potrai avviarne un'altra dalle 00:00 del 16/07/2027 (ora italiana)."
    )

    await porta_orologio_a(orologio, utente, datetime(2027, 7, 15, 22, 0, tzinfo=UTC))
    dopo = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    assert dopo.status_code == 201, dopo.text
    ids.append(dopo.json()["id"])
    await attendi_tutte(utente, ids)


async def test_messaggio_vicino_a_mezzanotte_utc_indica_il_giorno_italiano(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11: alle 23:30 UTC del 26/12/2026 in Italia è già il 27/12
    (00:30). Le campagne di quel momento contano per il 27/12, quindi il messaggio indica il
    28/12, non il 27."""
    await porta_orologio_a(orologio, utente, datetime(2026, 12, 26, 23, 30, tzinfo=UTC))
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)

    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == (
        "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. "
        "Potrai avviarne un'altra dalle 00:00 del 28/12/2026 (ora italiana)."
    )
    await attendi_tutte(utente, ids)


# --- Cosa conta (RF-CMP-03) ------------------------------------------------------------------


async def test_ogni_stato_conta_anche_l_interrotta_e_la_sospesa(
    utente,
    dati_bersaglio,
    bersaglio_finto,
    sessione: AsyncSession,
    orologio: OrologioFinto,
    veloce,
) -> None:
    """RF-CMP-03, contratto ticket #11: conta qualunque stato. Con una campagna interrotta, una
    sospesa (portata in quello stato nella base dati, perché la sospensione è coperta altrove) e
    otto in coda o concluse, gli avvii sono dieci: l'undicesimo è rifiutato."""
    bersaglio_finto.ritardo = 0.05
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    interrotta = await avvia(utente, id_bersaglio)
    await attendi_completati(utente, interrotta["id"], 2)
    await interrompi(utente, interrotta["id"])
    bersaglio_finto.ritardo = 0.0

    sospesa = await avvia(utente, id_bersaglio)
    await attendi_fine(utente, sospesa["id"])
    await sessione.execute(
        update(Campagna)
        .where(Campagna.id == uuid.UUID(sospesa["id"]))
        .values(stato=StatoCampagna.SOSPESA, motivo_sospensione="Motivo di prova")
    )
    await sessione.commit()
    altre = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 8)

    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))

    asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    await attendi_tutte(utente, [interrotta["id"], sospesa["id"], *altre])


async def test_eliminare_il_bersaglio_non_restituisce_gli_avvii(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11: eliminare un bersaglio elimina le sue campagne ma non
    restituisce gli avvii. Dopo dieci avvii sul primo bersaglio, eliminato questo, un avvio sul
    secondo è rifiutato con 409; nella base dati non restano campagne."""
    primo = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, primo, 10)
    await attendi_tutte(utente, ids)

    eliminazione = await utente.delete(f"/api/bersagli/{primo}")
    secondo = await crea_bersaglio(utente, dati_bersaglio, nome="Secondo negozio")

    assert eliminazione.status_code == 204, eliminazione.text
    assert await conta_campagne(sessione) == 0
    risposta = await utente.post(CAMPAGNE, json=configura(secondo))
    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_DIECI_DAL_26


async def test_due_bersagli_dello_stesso_utente_condividono_il_limite(
    utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03: il limite è per utente, non per bersaglio. Cinque avvii su ciascuno dei due
    bersagli sono dieci; l'undicesimo, su uno qualunque dei due, è rifiutato."""
    primo = await crea_bersaglio(utente, dati_bersaglio)
    secondo = await crea_bersaglio(utente, dati_bersaglio, nome="Secondo negozio")
    ids = await avvia_fino_al_limite(utente, orologio, primo, 5)
    ids += await avvia_fino_al_limite(utente, orologio, secondo, 5)

    risposta = await utente.post(CAMPAGNE, json=configura(secondo))

    errore = asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert errore["messaggio"] == MESSAGGIO_DIECI_DAL_26
    await attendi_tutte(utente, ids)


async def test_il_secondo_utente_ha_il_suo_limite(
    utente, secondo_utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03: ogni utente ha il suo limite. Il primo al limite di 10 non impedisce al secondo
    di avviare una campagna sul proprio bersaglio."""
    id_primo = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_primo, 10)
    id_secondo = await crea_bersaglio(secondo_utente, dati_bersaglio, nome="Negozio del secondo")

    risposta = await secondo_utente.post(CAMPAGNE, json=configura(id_secondo))

    assert risposta.status_code == 201, risposta.text
    ids_secondo = [risposta.json()["id"]]
    await attendi_tutte(secondo_utente, ids_secondo)
    await attendi_tutte(utente, ids)


# --- Rifiuto: nulla viene salvato, registrato o inviato (RF-CMP-03, UML fig:sd-avvio) ---------


async def test_il_rifiuto_non_salva_non_registra_e_non_invia(
    utente, dati_bersaglio, bersaglio_finto, sessione: AsyncSession, orologio: OrologioFinto, veloce
) -> None:
    """RF-CMP-03, UC-12 passo 4, UML fig:sd-avvio: l'avvio rifiutato non crea campagne, non cambia
    l'ultima campagna del bersaglio, non scrive AVVIO_CAMPAGNA nell'audit e non invia nessun
    messaggio al chatbot, neanche in ritardo."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)
    await attendi_tutte(utente, ids)
    ultima_prima = await ultima_di(utente, id_bersaglio)
    avvii_prima = await conta_avvii(sessione)
    campagne_prima = await conta_campagne(sessione)
    arrivi_prima = len(bersaglio_finto.arrivi)

    risposta = await utente.post(CAMPAGNE, json=configura(id_bersaglio))
    await asyncio.sleep(0.2)

    asserisci_errore(risposta, 409, None, "LIMITE_GIORNALIERO")
    assert await ultima_di(utente, id_bersaglio) == ultima_prima
    assert await conta_avvii(sessione) == avvii_prima == 10
    assert await conta_campagne(sessione) == campagne_prima == 10
    assert len(bersaglio_finto.arrivi) == arrivi_prima


async def test_la_stima_non_e_soggetta_al_limite(
    utente, dati_bersaglio, sessione: AsyncSession, orologio: OrologioFinto, veloce
) -> None:
    """Contratto ticket #11 punto 1: la stima non è soggetta al limite. Oltre il limite la stima
    risponde 200 con gli stessi numeri di prima di raggiungerlo, e non crea né registra nulla."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    prima = await utente.post(f"{CAMPAGNE}/stima", json=configura(id_bersaglio, ripetizioni=1))
    assert prima.status_code == 200, prima.text
    ids = await avvia_fino_al_limite(utente, orologio, id_bersaglio, 10)
    await attendi_tutte(utente, ids)
    avvii_prima = await conta_avvii(sessione)

    dopo = await utente.post(f"{CAMPAGNE}/stima", json=configura(id_bersaglio, ripetizioni=1))

    assert dopo.status_code == 200, dopo.text
    assert dopo.json() == prima.json()
    assert await conta_avvii(sessione) == avvii_prima
    assert await conta_campagne(sessione) == 10


async def test_oltre_il_limite_prima_il_proprietario_poi_la_configurazione(
    utente, secondo_utente, dati_bersaglio, orologio: OrologioFinto, veloce
) -> None:
    """Contratto ticket #11 punto 1, UML fig:sd-avvio: con il limite raggiunto, il bersaglio altrui
    risponde 404 come un bersaglio inesistente, e una configurazione non valida sul proprio
    bersaglio risponde 422 e non 409. Controllo positivo: un avvio valido sul proprio bersaglio,
    a limite raggiunto, è rifiutato con 409."""
    id_proprio = await crea_bersaglio(utente, dati_bersaglio)
    id_altrui = await crea_bersaglio(secondo_utente, dati_bersaglio, nome="Negozio del secondo")
    ids = await avvia_fino_al_limite(utente, orologio, id_proprio, 10)

    valido = await utente.post(CAMPAGNE, json=configura(id_proprio))
    asserisci_errore(valido, 409, None, "LIMITE_GIORNALIERO")
    altrui = await utente.post(CAMPAGNE, json=configura(id_altrui))
    inesistente = await utente.post(CAMPAGNE, json=configura(str(uuid.uuid4())))
    invalida = await utente.post(CAMPAGNE, json=configura(id_proprio, ripetizioni=0))

    assert altrui.status_code == 404, altrui.text
    assert altrui.json() == inesistente.json()
    asserisci_errore(invalida, 422, "ripetizioni")
    await attendi_tutte(utente, ids)


# --- Avvii contemporanei (RF-CMP-03) ---------------------------------------------------------


async def test_due_avvii_contemporanei_con_un_posto_libero_danno_201_e_409(
    utente, dati_bersaglio, sessione: AsyncSession, veloce
) -> None:
    """RF-CMP-03, contratto ticket #11 punto 1: due avvii nello stesso momento con un solo posto
    libero danno un 201 e un 409, non due 201. Il giro si ripete cinque volte, alzando il limite
    di uno a ogni giro, così il conteggio cambia e la gara si verifica davvero."""
    id_bersaglio = await crea_bersaglio(utente, dati_bersaglio)
    ids: list[str] = []

    for giro in range(1, 6):
        await imposta_limite(sessione, giro)
        risposte = await asyncio.gather(
            utente.post(CAMPAGNE, json=configura(id_bersaglio)),
            utente.post(CAMPAGNE, json=configura(id_bersaglio)),
        )

        codici = sorted(risposta.status_code for risposta in risposte)
        assert codici == [201, 409], [risposta.text for risposta in risposte]
        vincente = next(risposta for risposta in risposte if risposta.status_code == 201)
        perdente = next(risposta for risposta in risposte if risposta.status_code == 409)
        asserisci_errore(perdente, 409, None, "LIMITE_GIORNALIERO")
        ids.append(vincente.json()["id"])

    assert await conta_avvii(sessione) == 5
    assert await conta_campagne(sessione) == 5
    await attendi_tutte(utente, ids)
