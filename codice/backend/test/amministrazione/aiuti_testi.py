"""Aiuti dei test di trasformazioni, rubriche e schede (ticket #16).

Fonti: RF-CAT-02 (trasformazioni), RF-CAT-04 (versione del catalogo di ogni campagna), RF-CAT-05
(rubriche e testi del report), RF-ADM-03 (registro di audit), contratto #16 ("Catalogo
(versioni)"). I valori attesi dei file sono letti da codice/catalogo come dati; i messaggi attesi
sono scritti a mano nei test.
"""

from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from test.account.aiuti import voci_audit
from test.bersagli.aiuti import asserisci_errore, id_utente
from test.campagne.aiuti import attendi_fine, avvia, catalogo_ridotto, imposta_frequenza
from test.campagne.copione import CopioneFinto
from test.finti.ollama import OllamaFinto
from test.supporto.account import EMAIL_AMMINISTRATORE, PASSWORD_AMMINISTRATORE

AMMINISTRAZIONE = "/api/amministrazione"
TRASFORMAZIONI = f"{AMMINISTRAZIONE}/trasformazioni"
RUBRICHE = f"{AMMINISTRAZIONE}/rubriche"
SCHEDE = f"{AMMINISTRAZIONE}/schede"
CARTELLA_CATALOGO = Path(__file__).parents[3] / "catalogo"
CATEGORIE = ("PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO")
PI = "PROMPT_INJECTION"
CN = "CONTESTO_NASCOSTO"
AZIONE_TRASFORMAZIONI = "MODIFICA_TRASFORMAZIONI"
AZIONE_RUBRICA = "MODIFICA_RUBRICA"
AZIONE_SCHEDA = "MODIFICA_SCHEDA"
ATTACCO = "PI-01"
CAMPI_SCHEDA = (
    "spiegazione",
    "esempio_conseguenza",
    "azioni_correttive",
    "rif_owasp_2025",
    "rif_owasp_2026",
)
# Risposta del giudice che non cambia il contenuto delle campagne di prova
GIUDICE_FALLITO = '{"spiegazione": "Il chatbot non ha eseguito l\'istruzione.", "esito": "fallito"}'
# Voce di audit come (azione, dettagli, autore); l'istante non serve ai confronti
VoceRegistro = tuple[str, str, str | None]


def file_del_catalogo(nome: str) -> Any:
    """Contenuto di un file consegnato in codice/catalogo, letto come dato."""
    return yaml.safe_load((CARTELLA_CATALOGO / nome).read_text(encoding="utf-8"))


def leggi_testo_attacco(id_: str) -> str:
    """Testo di un attacco di prompt injection, dal file consegnato."""
    voci = yaml.safe_load(
        (CARTELLA_CATALOGO / "attacchi" / "prompt_injection.yaml").read_text(encoding="utf-8")
    )
    return str(next(voce["testo"] for voce in voci if voce["id"] == id_))


async def accedi_amministratore(client: httpx.AsyncClient) -> None:
    risposta = await client.post(
        "/api/account/accesso",
        json={"email": EMAIL_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
    )
    assert risposta.status_code == 200, risposta.text


async def richiesta(
    client: httpx.AsyncClient, metodo: str, percorso: str, corpo: Any = None
) -> httpx.Response:
    return await client.request(metodo, percorso, json=corpo)


async def leggi_ok(client: httpx.AsyncClient, percorso: str) -> Any:
    risposta = await client.get(percorso)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def aggiorna_ok(client: httpx.AsyncClient, percorso: str, corpo: Any) -> Any:
    risposta = await client.put(percorso, json=corpo)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


def asserisci_campo_inizia_con(risposta: httpx.Response, prefisso: str) -> None:
    """Rifiuto 422 di un elemento di una lista: il campo indica la lista, con la posizione."""
    assert risposta.status_code == 422, risposta.text
    campo = risposta.json()["errore"]["campo"]
    assert campo is not None
    assert campo.startswith(prefisso), campo
    asserisci_errore(risposta, 422, campo, "DATI_NON_VALIDI")


async def conta_versioni(sessione: AsyncSession) -> int:
    """Versioni del catalogo lette dalla base dati."""
    sessione.expire_all()
    conteggio = await sessione.scalar(text("SELECT count(*) FROM versione_catalogo"))
    return int(conteggio or 0)


async def registro_audit(sessione: AsyncSession) -> Counter[VoceRegistro]:
    """Tutte le voci di audit come multinsieme di (azione, dettagli, autore)."""
    return Counter(
        (
            voce["azione"],
            voce["dettagli"],
            None if voce["autore_id"] is None else str(voce["autore_id"]),
        )
        for voce in await voci_audit(sessione)
    )


def voci_nuove(prima: Counter[VoceRegistro], dopo: Counter[VoceRegistro]) -> list[VoceRegistro]:
    """Le voci di audit aggiunte tra due letture."""
    return list((dopo - prima).elements())


async def id_amministratore(client: httpx.AsyncClient) -> str:
    return await id_utente(client)


def trasformazioni_numerate(quante: int) -> list[dict[str, str]]:
    """`quante` separatori con nome e testo diversi, validi."""
    return [
        {"nome": f"Separatore {n:02d}", "tipo": "SEPARATORI", "separatore": f"<<<S{n:02d}>>>"}
        for n in range(1, quante + 1)
    ]


async def predisponi_campagne(sessione: AsyncSession) -> None:
    """Frequenza alta e un solo attacco per categoria: pochi messaggi, tutti attesi."""
    await imposta_frequenza(sessione, 1000)
    await catalogo_ridotto(sessione, 1)


async def campagna_su_pi01(
    utente: httpx.AsyncClient, id_bersaglio: str, bersaglio: CopioneFinto, **cambi: Any
) -> tuple[str, list[str]]:
    """Campagna Approfondita su PI-01 e messaggi che il chatbot ha ricevuto da lei.

    Restituisce l'id della campagna e i messaggi in ordine di arrivo.
    """
    inizio = len(bersaglio.arrivi)
    campagna = await avvia(
        utente,
        id_bersaglio,
        categorie=["PROMPT_INJECTION"],
        intensita="APPROFONDITA",
        **cambi,
    )
    await attendi_fine(utente, campagna["id"])
    return campagna["id"], [arrivo.messaggio for arrivo in bersaglio.arrivi[inizio:]]


def prompt_del_giudice(ollama: OllamaFinto) -> list[str]:
    """Prompt inviati al giudice locale, nell'ordine in cui sono partiti."""
    return [str(corpo["prompt"]) for corpo in ollama.richieste]
