"""Contatto per l'informativa: contratto #4 (GET /api/account/contatto), RNF-RIS-03 (informativa
conforme agli artt. 13-14 GDPR), decisione dell'issue #1 (titolare "Gruppo 32, progetto
didattico", contatto letto dalla configurazione).
"""

import httpx

from promptshield.configurazione import Configurazione
from test.account.aiuti import app_con_client

TITOLARE = "Gruppo 32, progetto didattico"
CONTATTO = "/api/account/contatto"
PERCORSO_IMPOSTAZIONI = "/api/amministrazione/impostazioni"
# Corpo valido di PUT /impostazioni (RF-ADM-02), con la durata di conservazione da fissare
SOGLIE = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5}


async def test_contatto_e_pubblico_e_riporta_titolare_e_contatto_dalla_configurazione(
    client: httpx.AsyncClient,
) -> None:
    """RNF-RIS-03 e issue #1: GET /api/account/contatto risponde 200 senza sessione, con il titolare
    'Gruppo 32, progetto didattico', il contatto della configurazione di prova e la durata di
    conservazione predefinita di 90 giorni (RNF-RIS-02).
    """
    risposta = await client.get(CONTATTO)

    assert risposta.status_code == 200
    assert risposta.json() == {
        "titolare": TITOLARE,
        "contatto": "contatto@example.org",
        "giorni_conservazione": 90,
    }


async def test_contatto_cambia_con_la_configurazione_e_il_titolare_resta_fisso(
    configurazione: Configurazione,
) -> None:
    """RNF-RIS-03 e issue #1: il contatto viene letto dalla configurazione; il titolare resta
    'Gruppo 32, progetto didattico'.
    """
    cfg = configurazione.model_copy(update={"contatto_informativa": "privacy@example.org"})

    async with app_con_client(cfg) as client:
        risposta = await client.get(CONTATTO)

    assert risposta.status_code == 200
    assert risposta.json() == {
        "titolare": TITOLARE,
        "contatto": "privacy@example.org",
        "giorni_conservazione": 90,
    }


async def test_contatto_riporta_la_durata_di_conservazione_impostata_dall_amministratore(
    client: httpx.AsyncClient, amministratore: httpx.AsyncClient
) -> None:
    """RNF-RIS-03 e RF-ADM-02: l'amministratore porta la durata di conservazione a 365 giorni; un
    visitatore senza sessione la legge dal contatto dell'informativa.
    """
    corpo = {
        "max_campagne_giornaliere": 10,
        "richieste_al_secondo": 2,
        "timeout_secondi": 30,
        "giorni_conservazione": 365,
        "soglie_gravita": SOGLIE,
    }
    modifica = await amministratore.put(PERCORSO_IMPOSTAZIONI, json=corpo)
    assert modifica.status_code == 200, modifica.text

    risposta = await client.get(CONTATTO)

    assert risposta.status_code == 200
    assert risposta.json()["giorni_conservazione"] == 365
