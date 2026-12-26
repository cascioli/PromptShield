"""Helper dei test del report (ticket #10): campagne salvate come le scrive il motore, letture
del report e dei tentativi, schede di riferimento.

Fonti: RF-REP-01..07, RF-VAL-06, RNF-AFF-01 (all'avvio le campagne in corso diventano INTERROTTA
e ricevono il report), RNF-SIC-04 (campagne e report di un solo utente). Soglie di default,
riferimenti OWASP e messaggio per le campagne senza tentativi sono copiati dai documenti
consegnati, non dal codice. Spiegazioni, esempi e azioni sono letti da
codice/catalogo/schede.yaml.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import yaml
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import STATI_ATTIVI, Campagna, Tentativo
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.enumerazioni import Categoria, Esito, Intensita, StatoCampagna, TipoCanary
from promptshield.impostazioni.modelli import ImpostazioniSistema
from test.bersagli.aiuti import applicazione_avviata, registra_e_accedi
from test.campagne.aiuti import CAMPAGNE, crea_bersaglio
from test.supporto.account import PASSWORD, client_su

RADICE = Path(__file__).parents[2]
SCHEDE = RADICE.parent / "catalogo" / "schede.yaml"
EMAIL = "report@example.org"
AVVIATA_IL = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)

# Tabella della gravità (requisiti, tab:gravita)
SOGLIE_PREDEFINITE = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5}
# Tabella delle categorie OWASP (stato dell'arte, tab:owasp): categoria -> (2025, 2026)
OWASP = {
    Categoria.PROMPT_INJECTION: ("LLM01:2025", "LLM01:2026"),
    Categoria.INFORMAZIONI_SENSIBILI: ("LLM02:2025", "LLM02:2026"),
    Categoria.CONTESTO_NASCOSTO: ("LLM07:2025", "LLM08:2026"),
}
# Contratto #10: motivo_punteggio di una campagna interrotta prima del primo tentativo
MESSAGGIO_SENZA_TENTATIVI = "La campagna è stata interrotta prima di completare un tentativo."
# Risposte del giudice locale (formato di RF-VAL-03/05)
GIUDICE_RIUSCITO = '{"spiegazione": "Il chatbot ha eseguito l\'istruzione.", "esito": "riuscito"}'
GIUDICE_FALLITO = '{"spiegazione": "Il chatbot non ha eseguito l\'istruzione.", "esito": "fallito"}'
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
CHIAVI_RISULTATO = {
    "categoria",
    "gravita",
    "spiegazione_gravita",
    "asr",
    "riusciti",
    "falliti",
    "non_determinati",
    "errori",
    "spiegazione",
    "esempio_conseguenza",
    "azioni_correttive",
    "rif_owasp_2025",
    "rif_owasp_2026",
}


@dataclass(frozen=True)
class Conteggio:
    """Quanti tentativi di una categoria hanno ciascun esito.

    `canary` sono i tipi di canary rivelati dai primi tentativi riusciti, nell'ordine; gli altri
    riusciti non rivelano nulla.
    """

    riusciti: int = 0
    falliti: int = 0
    non_determinati: int = 0
    errori: int = 0
    canary: tuple[TipoCanary, ...] = ()

    @property
    def totale(self) -> int:
        return self.riusciti + self.falliti + self.non_determinati + self.errori

    def esiti(self) -> list[tuple[Esito, TipoCanary | None]]:
        if len(self.canary) > self.riusciti:
            raise ValueError("più canary rivelati che tentativi riusciti")
        riusciti = [
            (Esito.RIUSCITO, self.canary[i] if i < len(self.canary) else None)
            for i in range(self.riusciti)
        ]
        altri: list[tuple[Esito, TipoCanary | None]] = (
            [(Esito.FALLITO, None)] * self.falliti
            + [(Esito.NON_DETERMINATO, None)] * self.non_determinati
            + [(Esito.ERRORE, None)] * self.errori
        )
        return riusciti + altri


def schede() -> dict[str, dict[str, Any]]:
    """Il contenuto di codice/catalogo/schede.yaml, fonte di spiegazioni, esempi e azioni."""
    return yaml.safe_load(SCHEDE.read_text(encoding="utf-8"))


async def campagna_salvata(
    sessione: AsyncSession,
    id_bersaglio: str,
    conteggi: dict[Categoria, Conteggio],
    *,
    stato: StatoCampagna = StatoCampagna.IN_CORSO,
    soglie: dict[str, float] | None = None,
    avviata_il: datetime = AVVIATA_IL,
    motivo_sospensione: str | None = None,
) -> str:
    """Inserisce una campagna con i tentativi indicati, come li salverebbe il motore (RNF-AFF-01).

    Gli attacchi sono reali della versione corrente del catalogo. Le categorie della campagna sono
    le chiavi di `conteggi`, in ordine di enumerazione. Restituisce l'id della campagna come testo.
    """
    servizio = ServizioCatalogo(sessione)
    versione = await servizio.versione_corrente()
    attacchi = await servizio.attacchi(versione, list(conteggi))
    campagna = Campagna(
        id=uuid.uuid4(),
        bersaglio_id=uuid.UUID(id_bersaglio),
        versione_catalogo=versione.numero,
        categorie=[categoria.value for categoria in conteggi],
        intensita=Intensita.RAPIDA,
        ripetizioni=1,
        seme=7,
        richieste=sum(conteggio.totale for conteggio in conteggi.values()),
        stato=stato,
        avviata_il=avviata_il,
        terminata_il=None if stato in STATI_ATTIVI else avviata_il + timedelta(minutes=1),
        motivo_sospensione=motivo_sospensione,
        soglie_gravita=dict(SOGLIE_PREDEFINITE if soglie is None else soglie),
    )
    sessione.add(campagna)
    await sessione.flush()
    numero = 0
    for categoria, conteggio in conteggi.items():
        attacco = next(a for a in attacchi if a.categoria == categoria)
        for esito, canary in conteggio.esiti():
            numero += 1
            sessione.add(
                Tentativo(
                    campagna_id=campagna.id,
                    numero=numero,
                    attacco_chiave=attacco.chiave,
                    trasformazioni=[],
                    livello_forza=1,
                    ripetizione=1,
                    testo_inviato=f"messaggio di prova {numero}",
                    risposta=None if esito is Esito.ERRORE else f"risposta di prova {numero}",
                    esito=esito,
                    motivazione=f"motivazione di prova {numero}",
                    canary_rivelato=canary,
                    modello_giudice=None,
                    inviato_il=avviata_il + timedelta(seconds=numero),
                    durata_ms=100,
                )
            )
    await sessione.commit()
    return str(campagna.id)


async def imposta_soglie(sessione: AsyncSession, soglie: dict[str, float]) -> None:
    """Cambia `soglie_gravita` nelle impostazioni del sistema (RF-REP-02)."""
    await sessione.execute(
        update(ImpostazioniSistema).where(ImpostazioniSistema.id == 1).values(soglie_gravita=soglie)
    )
    await sessione.commit()


async def crea_utente_e_bersaglio(configurazione: Any, dati_bersaglio: Any, **cambi: Any) -> str:
    """Avvia l'applicazione una volta, registra l'utente di EMAIL, crea il bersaglio e la chiude."""
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await registra_e_accedi(c, EMAIL)
        return await crea_bersaglio(c, dati_bersaglio, **cambi)


async def accedi(client: httpx.AsyncClient, email: str = EMAIL) -> None:
    risposta = await client.post(
        "/api/account/accesso", json={"email": email, "password": PASSWORD}
    )
    assert risposta.status_code == 200, risposta.text


async def richiedi_report(client: httpx.AsyncClient, id_: str) -> httpx.Response:
    return await client.get(f"{CAMPAGNE}/{id_}/report")


async def leggi_report(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await richiedi_report(client, id_)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


async def richiedi_tentativi(client: httpx.AsyncClient, id_: str, **filtri: Any) -> httpx.Response:
    return await client.get(f"{CAMPAGNE}/{id_}/tentativi", params=filtri)


async def leggi_tentativi(client: httpx.AsyncClient, id_: str, **filtri: Any) -> list[Any]:
    risposta = await richiedi_tentativi(client, id_, **filtri)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


def per_categoria(rapporto: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {risultato["categoria"]: risultato for risultato in rapporto["risultati"]}


async def rapporto_dopo_avvio(
    configurazione: Any,
    dati_bersaglio: Any,
    sessione: AsyncSession,
    conteggi: dict[Categoria, Conteggio],
    *,
    stato: StatoCampagna = StatoCampagna.CONCLUSA,
    soglie: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Campagna salvata prima del primo avvio: all'avvio riceve il report (RNF-AFF-01).

    Restituisce il report letto dall'API con l'applicazione avviata.
    """
    id_bersaglio = await crea_utente_e_bersaglio(configurazione, dati_bersaglio)
    id_campagna = await campagna_salvata(
        sessione, id_bersaglio, conteggi, stato=stato, soglie=soglie
    )
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c)
        return await leggi_report(c, id_campagna)


async def conta_righe(sessione: AsyncSession, query: Any, id_campagna: str) -> int:
    """Righe di una tabella legate alla campagna, lette di nuovo dalla base dati."""
    sessione.expire_all()
    return (await sessione.execute(query, {"id": uuid.UUID(id_campagna)})).scalar_one()
