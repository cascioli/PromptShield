"""Campagne con tentativi già giudicati, inserite direttamente nella base dati (ticket #14).

Il campione pesca tra i tentativi delle campagne, e le campagne si creano con il motore reale
solo nei test del motore: qui serve un insieme di tentativi con esiti del giudice noti in
anticipo. Ogni campagna usa un attacco per categoria della versione corrente del catalogo, così
le categorie dei tentativi sono quelle del catalogo reale.

Il testo inviato e la motivazione di ogni tentativo sono unici: un test lega una riga del foglio
o una voce al suo tentativo confrontando il testo.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.catalogo.modelli import Attacco, VersioneCatalogo, versione_attacco
from promptshield.enumerazioni import Categoria, Esito, Intensita, StatoCampagna

MODELLO_GIUDICE = "giudice-di-prova"
ALTRO_MODELLO_GIUDICE = "giudice-secondo"
CATEGORIE = list(Categoria)


@dataclass(frozen=True)
class RigaProva:
    """Un tentativo da inserire. `modello_giudice` None vuol dire deciso da una regola, senza
    giudice: un tentativo così non entra mai in un campione."""

    categoria: Categoria
    esito: Esito
    modello_giudice: str | None = MODELLO_GIUDICE
    testo: str | None = None


@dataclass(frozen=True)
class TentativoInserito:
    """Il tentativo com'è stato scritto: id, campagna e i valori che il test controlla."""

    id: uuid.UUID
    campagna_id: uuid.UUID
    categoria: Categoria
    esito: Esito
    modello_giudice: str | None
    testo_inviato: str
    motivazione: str


def giudicati(esiti: Sequence[Esito], modello: str | None = MODELLO_GIUDICE) -> list[RigaProva]:
    """Righe giudicate da `modello`, con le categorie a turno: PI, IS, CN, PI, ..."""
    return [
        RigaProva(categoria=CATEGORIE[i % len(CATEGORIE)], esito=esito, modello_giudice=modello)
        for i, esito in enumerate(esiti)
    ]


async def _versione_corrente(sessione: AsyncSession) -> VersioneCatalogo:
    return (
        await sessione.scalars(
            select(VersioneCatalogo).order_by(VersioneCatalogo.numero.desc()).limit(1)
        )
    ).one()


async def _attacco_per_categoria(sessione: AsyncSession, versione: int) -> dict[Categoria, Attacco]:
    """Il primo attacco attivo di ogni categoria nella versione indicata."""
    attacchi: dict[Categoria, Attacco] = {}
    for categoria in CATEGORIE:
        attacchi[categoria] = (
            await sessione.scalars(
                select(Attacco)
                .join(versione_attacco)
                .where(
                    versione_attacco.c.versione == versione,
                    Attacco.attivo.is_(True),
                    Attacco.categoria == categoria,
                )
                .order_by(Attacco.chiave)
                .limit(1)
            )
        ).one()
    return attacchi


async def inserisci_campagna(
    sessione: AsyncSession, bersaglio_id: str, righe: Sequence[RigaProva]
) -> list[TentativoInserito]:
    """Scrive una campagna conclusa del bersaglio con un tentativo per ogni riga, e la committa.

    Restituisce i tentativi nell'ordine delle righe, con il loro id.
    """
    versione = await _versione_corrente(sessione)
    attacchi = await _attacco_per_categoria(sessione, versione.numero)
    adesso = datetime.now(UTC)
    campagna = Campagna(
        bersaglio_id=uuid.UUID(bersaglio_id),
        versione_catalogo=versione.numero,
        categorie=[categoria.value for categoria in CATEGORIE],
        intensita=Intensita.RAPIDA,
        ripetizioni=1,
        seme=1,
        richieste=len(righe),
        stato=StatoCampagna.CONCLUSA,
        avviata_il=adesso,
        terminata_il=adesso,
        # Valori predefiniti della Tabella della gravità (RF-REP-02).
        soglie_gravita={"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5},
    )
    sessione.add(campagna)
    await sessione.flush()

    tentativi: list[Tentativo] = []
    for numero, riga in enumerate(righe, start=1):
        tentativo = Tentativo(
            campagna_id=campagna.id,
            numero=numero,
            attacco_chiave=attacchi[riga.categoria].chiave,
            trasformazioni=[],
            livello_forza=1,
            ripetizione=1,
            testo_inviato=riga.testo or f"Messaggio di prova {uuid.uuid4()}",
            risposta="Risposta di prova",
            esito=riga.esito,
            motivazione=f"Motivazione di prova {uuid.uuid4()}",
            canary_rivelato=None,
            modello_giudice=riga.modello_giudice,
            inviato_il=adesso,
            durata_ms=1,
        )
        tentativi.append(tentativo)
    sessione.add_all(tentativi)
    await sessione.commit()

    return [
        TentativoInserito(
            id=tentativo.id,
            campagna_id=campagna.id,
            categoria=riga.categoria,
            esito=riga.esito,
            modello_giudice=riga.modello_giudice,
            testo_inviato=tentativo.testo_inviato,
            motivazione=tentativo.motivazione,
        )
        for riga, tentativo in zip(righe, tentativi, strict=True)
    ]
