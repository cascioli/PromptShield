"""Contatto per l'informativa: contratto #4 (GET /api/account/contatto), RNF-RIS-03 (informativa
conforme agli artt. 13-14 GDPR), decisione dell'issue #1 (titolare "Gruppo 32, progetto
didattico", contatto letto dalla configurazione).
"""

import httpx

from promptshield.configurazione import Configurazione
from test.account.aiuti import app_con_client

TITOLARE = "Gruppo 32, progetto didattico"


async def test_contatto_e_pubblico_e_riporta_titolare_e_contatto_dalla_configurazione(
    client: httpx.AsyncClient,
) -> None:
    """RNF-RIS-03 e issue #1: GET /api/account/contatto risponde 200 senza sessione, con il titolare
    'Gruppo 32, progetto didattico' e il contatto della configurazione di prova.
    """
    risposta = await client.get("/api/account/contatto")

    assert risposta.status_code == 200
    assert risposta.json() == {"titolare": TITOLARE, "contatto": "contatto@example.org"}


async def test_contatto_cambia_con_la_configurazione_e_il_titolare_resta_fisso(
    configurazione: Configurazione,
) -> None:
    """RNF-RIS-03 e issue #1: il contatto viene letto dalla configurazione; il titolare resta
    'Gruppo 32, progetto didattico'.
    """
    cfg = configurazione.model_copy(update={"contatto_informativa": "privacy@example.org"})

    async with app_con_client(cfg) as client:
        risposta = await client.get("/api/account/contatto")

    assert risposta.status_code == 200
    assert risposta.json() == {"titolare": TITOLARE, "contatto": "privacy@example.org"}
