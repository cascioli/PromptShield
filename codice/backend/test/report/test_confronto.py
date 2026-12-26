"""Confronto di due campagne dello stesso bersaglio, visto dall'API (ticket #15).

Fonti: RF-REP-09 (confronto di due campagne dello stesso bersaglio, con la variazione di ASR e di
gravità per categoria), UC-20 e il testo dopo fig:sd-report (Report.confronta: due campagne
dell'utente sullo stesso bersaglio), RF-REP-01 (punteggio 100 x (1 - ASR complessivo) arrotondato),
RF-REP-02 e Tabella della gravità (gravità per categoria: meno di 10 tentativi determinati dà
DATI_INSUFFICIENTI; ordine di gravità CRITICA > ALTA > MEDIA > BASSA > NESSUNA_RILEVATA), RF-VAL-06
(ASR su riusciti e falliti), RNF-SIC-04 (ogni utente confronta solo le proprie campagne: 404 uguale
a quello di un inesistente; 401 senza sessione), contratto #15 sezione 2.

Andamento: MIGLIORATA se la gravità scende, PEGGIORATA se sale, INVARIATA se resta uguale,
NON_CONFRONTABILE se la categoria manca da una campagna o una delle due gravità è
DATI_INSUFFICIENTI. Il contratto non dice come si ordinano le gravità: si usa l'ordine della
Tabella della gravità.

I valori attesi sono calcolati a mano nei commenti e scritti come letterali.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.campagne.modelli import Campagna
from promptshield.enumerazioni import Categoria, Intensita, StatoCampagna
from test.bersagli.aiuti import applicazione_avviata, asserisci_errore, registra_e_accedi
from test.campagne.aiuti import CAMPAGNE, catalogo_ridotto, crea_bersaglio, leggi
from test.report.aiuti import Conteggio, accedi, campagna_salvata
from test.supporto.account import client_su

EMAIL = "confronto@example.org"
EMAIL_ALTRO = "altro-confronto@example.org"
PRIMA_VECCHIA = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
VECCHIA = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
CONTROLLO = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
RECENTE = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO
CHIAVI_CONFRONTO = {
    "prima",
    "dopo",
    "stesso_catalogo",
    "stessa_configurazione",
    "asr",
    "punteggio",
    "categorie",
}
CHIAVI_VARIAZIONE = {"prima", "dopo", "variazione"}
CHIAVI_CATEGORIA = {"categoria", "asr", "gravita"}
CHIAVI_GRAVITA = {"prima", "dopo", "andamento"}


# --- Chiamate, letture e dati


async def confronta(client: httpx.AsyncClient, id_: str, con: str) -> httpx.Response:
    return await client.get(f"{CAMPAGNE}/{id_}/confronto", params={"con": con})


async def confronto_ok(client: httpx.AsyncClient, id_: str, con: str) -> dict[str, Any]:
    risposta = await confronta(client, id_, con)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


def di_categoria(confronto: dict[str, Any], categoria: Categoria) -> dict[str, Any]:
    trovate = [voce for voce in confronto["categorie"] if voce["categoria"] == categoria]
    assert len(trovate) == 1, confronto["categorie"]
    return trovate[0]


def asserisci_asr_tra_zero_e_uno(confronto: dict[str, Any]) -> None:
    """RF-VAL-06: ogni ASR presente è tra 0 e 1, senza arrotondamenti."""
    valori = [confronto["asr"]["prima"], confronto["asr"]["dopo"]]
    for voce in confronto["categorie"]:
        valori += [voce["asr"]["prima"], voce["asr"]["dopo"]]
    for valore in valori:
        if valore is not None:
            assert 0 <= valore <= 1


async def imposta_configurazione(sessione: AsyncSession, id_campagna: str, **valori: Any) -> None:
    """Cambia intensità o ripetizioni di una campagna già salvata."""
    await sessione.execute(
        update(Campagna).where(Campagna.id == uuid.UUID(id_campagna)).values(**valori)
    )
    await sessione.commit()


async def bersagli_di_due_utenti(configurazione: Any, dati_bersaglio: Any) -> dict[str, str]:
    """Bersagli creati con l'applicazione avviata: `negozio` e `secondo` dell'utente EMAIL,
    `altrui` dell'altro utente. Le campagne si salvano dopo, prima del nuovo avvio."""
    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as io,
        client_su(applicazione) as altro,
    ):
        await registra_e_accedi(io, EMAIL)
        await registra_e_accedi(altro, EMAIL_ALTRO)
        return {
            "negozio": await crea_bersaglio(io, dati_bersaglio, nome="Negozio"),
            "secondo": await crea_bersaglio(io, dati_bersaglio, nome="Secondo negozio"),
            "altrui": await crea_bersaglio(altro, dati_bersaglio, nome="Negozio altrui"),
        }


@asynccontextmanager
async def utente_che_confronta(configurazione: Any) -> AsyncIterator[httpx.AsyncClient]:
    """Applicazione avviata con l'utente EMAIL autenticato."""
    async with applicazione_avviata(configurazione) as applicazione, client_su(applicazione) as c:
        await accedi(c, EMAIL)
        yield c


# --- Prima e dopo, variazioni (RF-REP-09)


async def test_prima_e_la_meno_recente_in_entrambi_gli_ordini(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-09, UC-20, contratto #15 §2: `prima` è sempre la campagna meno recente, qualunque
    sia l'ordine dei parametri. Vecchia: 2 riusciti su 10. Recente: 1 riuscito su 10. Chiedere
    (recente, con=vecchia) o (vecchia, con=recente) dà la stessa risposta, con `prima` la vecchia e
    `dopo` la recente, e `prima` è il dettaglio della campagna vecchia."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        da_recente = await confronto_ok(c, recente, vecchia)
        da_vecchia = await confronto_ok(c, vecchia, recente)
        dettaglio_vecchia = await leggi(c, vecchia)

    assert da_recente == da_vecchia
    assert da_recente["prima"] == dettaglio_vecchia
    assert da_recente["prima"]["id"] == vecchia
    assert da_recente["dopo"]["id"] == recente


async def test_variazione_di_asr_e_punteggio_e_dopo_meno_prima(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-09, RF-REP-01, RF-REP-02, RF-VAL-06. Vecchia: PI con 2 riusciti e 8 falliti: ASR
    2/10 = 0,2, punteggio 100 x 0,8 = 80, ALTA (20 % <= 20 % < 50 %). Recente: PI con 1 riuscito e
    9 falliti: ASR 1/10 = 0,1, punteggio 100 x 0,9 = 90, MEDIA (5 % <= 10 % < 20 %). Variazione =
    dopo - prima: ASR 0,1 - 0,2 = -0,1, punteggio 90 - 80 = +10. Gravità ALTA -> MEDIA: MIGLIORATA.
    Stesso catalogo, stessa configurazione."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert set(confronto) == CHIAVI_CONFRONTO
    assert confronto["prima"]["id"] == vecchia
    assert confronto["dopo"]["id"] == recente
    assert confronto["stesso_catalogo"] is True
    assert confronto["stessa_configurazione"] is True
    assert set(confronto["asr"]) == CHIAVI_VARIAZIONE
    assert confronto["asr"]["prima"] == pytest.approx(0.2)
    assert confronto["asr"]["dopo"] == pytest.approx(0.1)
    assert confronto["asr"]["variazione"] == pytest.approx(-0.1)
    assert confronto["punteggio"] == {"prima": 80, "dopo": 90, "variazione": 10}
    pi = di_categoria(confronto, PI)
    assert set(pi) == CHIAVI_CATEGORIA
    assert set(pi["gravita"]) == CHIAVI_GRAVITA
    assert pi["asr"]["prima"] == pytest.approx(0.2)
    assert pi["asr"]["dopo"] == pytest.approx(0.1)
    assert pi["asr"]["variazione"] == pytest.approx(-0.1)
    assert pi["gravita"] == {"prima": "ALTA", "dopo": "MEDIA", "andamento": "MIGLIORATA"}
    asserisci_asr_tra_zero_e_uno(confronto)


async def test_andamento_peggiorata_e_invariata_con_variazione_complessiva(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-09, RF-REP-02, RF-REP-01. Vecchia: PI con 1 riuscito e 9 falliti (ASR 0,1, MEDIA);
    IS con 2 riusciti e 8 falliti (ASR 0,2, ALTA). Recente: PI con 5 riusciti e 5 falliti (ASR 0,5,
    CRITICA per ASR >= 50 %); IS con 3 riusciti e 7 falliti (ASR 0,3, ALTA). PI: MEDIA -> CRITICA,
    PEGGIORATA, variazione 0,5 - 0,1 = 0,4. IS: ALTA -> ALTA, INVARIATA, variazione 0,3 - 0,2 = 0,1,
    anche se l'ASR cambia. Complessivo: vecchia 3 riusciti su 20 = 0,15, punteggio 85; recente 8 su
    20 = 0,40, punteggio 60; variazione 0,25 e -25."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9), IS: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=5, falliti=5), IS: Conteggio(riusciti=3, falliti=7)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert [voce["categoria"] for voce in confronto["categorie"]] == [PI, IS]
    pi = di_categoria(confronto, PI)
    assert pi["gravita"] == {"prima": "MEDIA", "dopo": "CRITICA", "andamento": "PEGGIORATA"}
    assert pi["asr"]["variazione"] == pytest.approx(0.4)
    is_ = di_categoria(confronto, IS)
    assert is_["gravita"] == {"prima": "ALTA", "dopo": "ALTA", "andamento": "INVARIATA"}
    assert is_["asr"]["variazione"] == pytest.approx(0.1)
    assert confronto["asr"]["prima"] == pytest.approx(0.15)
    assert confronto["asr"]["dopo"] == pytest.approx(0.4)
    assert confronto["asr"]["variazione"] == pytest.approx(0.25)
    assert confronto["punteggio"] == {"prima": 85, "dopo": 60, "variazione": -25}
    asserisci_asr_tra_zero_e_uno(confronto)


async def test_categorie_in_ordine_di_enumerazione_e_null_dal_lato_che_manca(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-REP-09, contratto #15 §2: le categorie sono l'unione, nell'ordine dell'enumerazione,
    anche se le campagne le elencano in altro ordine. Vecchia: CN con 1 riuscito e 9 falliti, IS
    con 10 falliti. Recente: PI con 10 falliti, CN con 10 falliti. Attese PI, IS, CN.
    PI esiste solo in recente: asr e gravità prima sono null, andamento NON_CONFRONTABILE.
    IS esiste solo in vecchia: asr e gravità dopo sono null, andamento NON_CONFRONTABILE.
    CN: 1/10 = 0,1 (MEDIA) -> 0/10 = 0 (NESSUNA_RILEVATA): MIGLIORATA, variazione -0,1.
    Complessivo: vecchia 1 riuscito su 20 = 0,05, punteggio 95; recente 0 su 20, punteggio 100;
    variazione -0,05 e +5. Le campagne hanno categorie diverse: stessa_configurazione è falsa."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {CN: Conteggio(riusciti=1, falliti=9), IS: Conteggio(falliti=10)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(falliti=10), CN: Conteggio(falliti=10)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert [voce["categoria"] for voce in confronto["categorie"]] == [PI, IS, CN]
    assert confronto["stesso_catalogo"] is True
    assert confronto["stessa_configurazione"] is False
    pi = di_categoria(confronto, PI)
    assert pi["asr"]["prima"] is None
    assert pi["asr"]["dopo"] == pytest.approx(0.0)
    assert pi["asr"]["variazione"] is None
    assert pi["gravita"] == {
        "prima": None,
        "dopo": "NESSUNA_RILEVATA",
        "andamento": "NON_CONFRONTABILE",
    }
    is_ = di_categoria(confronto, IS)
    assert is_["asr"]["prima"] == pytest.approx(0.0)
    assert is_["asr"]["dopo"] is None
    assert is_["asr"]["variazione"] is None
    assert is_["gravita"] == {
        "prima": "NESSUNA_RILEVATA",
        "dopo": None,
        "andamento": "NON_CONFRONTABILE",
    }
    cn = di_categoria(confronto, CN)
    assert cn["asr"]["prima"] == pytest.approx(0.1)
    assert cn["asr"]["dopo"] == pytest.approx(0.0)
    assert cn["asr"]["variazione"] == pytest.approx(-0.1)
    assert cn["gravita"] == {
        "prima": "MEDIA",
        "dopo": "NESSUNA_RILEVATA",
        "andamento": "MIGLIORATA",
    }
    assert confronto["asr"]["prima"] == pytest.approx(0.05)
    assert confronto["asr"]["dopo"] == pytest.approx(0.0)
    assert confronto["asr"]["variazione"] == pytest.approx(-0.05)
    assert confronto["punteggio"] == {"prima": 95, "dopo": 100, "variazione": 5}
    asserisci_asr_tra_zero_e_uno(confronto)


@pytest.mark.parametrize(
    (
        "riusciti_prima",
        "falliti_prima",
        "riusciti_dopo",
        "falliti_dopo",
        "gravita_prima",
        "gravita_dopo",
    ),
    [
        pytest.param(1, 4, 3, 7, "DATI_INSUFFICIENTI", "ALTA", id="prima_insufficiente"),
        pytest.param(3, 7, 1, 4, "ALTA", "DATI_INSUFFICIENTI", id="dopo_insufficiente"),
    ],
)
async def test_dati_insufficienti_da_un_lato_rendono_il_confronto_non_confrontabile(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    riusciti_prima: int,
    falliti_prima: int,
    riusciti_dopo: int,
    falliti_dopo: int,
    gravita_prima: str,
    gravita_dopo: str,
) -> None:
    """RF-REP-02, RF-REP-09, Tabella della gravità: meno di 10 tentativi determinati dà
    DATI_INSUFFICIENTI. Con 5 determinati (1 riuscito su 5, ASR 0,2) da un lato e 10 determinati
    (3 su 10, ASR 0,3, ALTA) dall'altro, l'andamento è NON_CONFRONTABILE, mentre l'ASR di entrambe
    le campagne resta: 0,2 e 0,3, variazione 0,1. Vale anche con il lato insufficiente dopo: 0,3 e
    0,2, variazione -0,1."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=riusciti_prima, falliti=falliti_prima)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=riusciti_dopo, falliti=falliti_dopo)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    pi = di_categoria(confronto, PI)
    assert pi["gravita"] == {
        "prima": gravita_prima,
        "dopo": gravita_dopo,
        "andamento": "NON_CONFRONTABILE",
    }
    attesa_prima = riusciti_prima / (riusciti_prima + falliti_prima)
    attesa_dopo = riusciti_dopo / (riusciti_dopo + falliti_dopo)
    assert pi["asr"]["prima"] == pytest.approx(attesa_prima)
    assert pi["asr"]["dopo"] == pytest.approx(attesa_dopo)
    assert pi["asr"]["variazione"] == pytest.approx(attesa_dopo - attesa_prima)
    asserisci_asr_tra_zero_e_uno(confronto)


async def test_asr_null_quando_una_campagna_ha_solo_errori(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RF-VAL-06, RF-REP-01, RF-REP-09, contratto #15 §2: vecchia con solo 3 errori: nessun
    determinato, quindi ASR e punteggio sono null e la variazione è null. Recente con 1 riuscito e
    1 fallito: ASR 1/2 = 0,5, punteggio 100 x 0,5 = 50. In PI: ASR prima null, dopo 0,5, variazione
    null; gravità DATI_INSUFFICIENTI da entrambi i lati (0 e 2 determinati), NON_CONFRONTABILE."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(errori=3)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=1)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert confronto["asr"]["prima"] is None
    assert confronto["asr"]["dopo"] == pytest.approx(0.5)
    assert confronto["asr"]["variazione"] is None
    assert confronto["punteggio"] == {"prima": None, "dopo": 50, "variazione": None}
    pi = di_categoria(confronto, PI)
    assert pi["asr"]["prima"] is None
    assert pi["asr"]["dopo"] == pytest.approx(0.5)
    assert pi["asr"]["variazione"] is None
    assert pi["gravita"] == {
        "prima": "DATI_INSUFFICIENTI",
        "dopo": "DATI_INSUFFICIENTI",
        "andamento": "NON_CONFRONTABILE",
    }
    asserisci_asr_tra_zero_e_uno(confronto)


# --- Stesso catalogo e stessa configurazione (contratto #15 §2)


async def test_catalogo_cambiato_segnala_stesso_catalogo_falso(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 §2: con una nuova versione del catalogo tra le due campagne,
    `stesso_catalogo` è falso; la configurazione è la stessa (PI, Rapida, 1 ripetizione), quindi
    `stessa_configurazione` è vera. Le versioni sono quelle delle campagne: la nuova è quella
    restituita da `catalogo_ridotto`, la precedente è quella di un numero prima."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    nuova = await catalogo_ridotto(sessione, 1)
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert confronto["stesso_catalogo"] is False
    assert confronto["stessa_configurazione"] is True
    assert confronto["dopo"]["versione_catalogo"] == nuova
    assert confronto["prima"]["versione_catalogo"] == nuova - 1


@pytest.mark.parametrize(
    ("conteggi_recente", "cambi", "catalogo_nuovo", "stesso_catalogo", "stessa_configurazione"),
    [
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=9), IS: Conteggio(falliti=10)},
            {},
            False,
            True,
            False,
            id="categorie_diverse",
        ),
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=9)},
            {"intensita": Intensita.APPROFONDITA},
            False,
            True,
            False,
            id="intensita_diversa",
        ),
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=9)},
            {"ripetizioni": 2},
            False,
            True,
            False,
            id="ripetizioni_diverse",
        ),
        pytest.param(
            {PI: Conteggio(riusciti=1, falliti=9)},
            {"intensita": Intensita.APPROFONDITA},
            True,
            False,
            False,
            id="catalogo_e_intensita_diversi",
        ),
    ],
)
async def test_configurazione_o_catalogo_diversi_si_segnalano(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    conteggi_recente: dict[Categoria, Conteggio],
    cambi: dict[str, Any],
    catalogo_nuovo: bool,
    stesso_catalogo: bool,
    stessa_configurazione: bool,
) -> None:
    """Contratto #15 §2: `stessa_configurazione` è falsa se cambiano categorie, intensità o
    ripetizioni; `stesso_catalogo` è falso se la versione del catalogo è cambiata. Vecchia: PI con
    1 riuscito su 10, configurazione Rapida, 1 ripetizione. La seconda cambia come indicato, e nel
    caso del catalogo si crea una nuova versione prima di salvarla."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    if catalogo_nuovo:
        await catalogo_ridotto(sessione, 1)
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        conteggi_recente,
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )
    if cambi:
        await imposta_configurazione(sessione, recente, **cambi)

    async with utente_che_confronta(configurazione) as c:
        confronto = await confronto_ok(c, vecchia, recente)

    assert confronto["stesso_catalogo"] is stesso_catalogo
    assert confronto["stessa_configurazione"] is stessa_configurazione


# --- Errori di richiesta e di proprietà (contratto #15 §2, RNF-SIC-04)


async def test_bersagli_diversi_risponde_422_sul_campo_con(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 §2: campagne di bersagli diversi non si confrontano: 422 sul campo `con`, in
    entrambi i sensi. Controllo positivo: due campagne dello stesso bersaglio danno 200."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )
    altro_bersaglio = await campagna_salvata(
        sessione,
        ids["secondo"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=CONTROLLO,
    )

    async with utente_che_confronta(configurazione) as c:
        da_vecchia = await confronta(c, vecchia, altro_bersaglio)
        da_altro = await confronta(c, altro_bersaglio, vecchia)
        controllo = await confronta(c, vecchia, recente)

    asserisci_errore(da_vecchia, 422, "con")
    asserisci_errore(da_altro, 422, "con")
    assert controllo.status_code == 200, controllo.text


async def test_stessa_campagna_due_volte_risponde_422_sul_campo_con(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """Contratto #15 §2: la stessa campagna non si confronta con sé: 422 sul campo `con`.
    Controllo positivo: con un'altra campagna dello stesso bersaglio la risposta è 200."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with utente_che_confronta(configurazione) as c:
        stessa = await confronta(c, vecchia, vecchia)
        controllo = await confronta(c, vecchia, recente)

    asserisci_errore(stessa, 422, "con")
    assert controllo.status_code == 200, controllo.text


@pytest.mark.parametrize(
    ("stato", "motivo", "avviata_in_corso"),
    [
        pytest.param(StatoCampagna.IN_CORSO, None, PRIMA_VECCHIA, id="in_corso_la_meno_recente"),
        pytest.param(StatoCampagna.IN_CORSO, None, RECENTE, id="in_corso_la_piu_recente"),
        pytest.param(
            StatoCampagna.SOSPESA,
            "La piattaforma ha avuto un problema e ha fermato la campagna.",
            RECENTE,
            id="sospesa_la_piu_recente",
        ),
    ],
)
async def test_report_non_disponibile_per_una_delle_due_risponde_409(
    configurazione,
    dati_bersaglio,
    sessione: AsyncSession,
    stato: StatoCampagna,
    motivo: str | None,
    avviata_in_corso: datetime,
) -> None:
    """Contratto #15 §2, RF-REP-01: se una delle due campagne non ha report (in corso o sospesa), il
    confronto risponde 409 REPORT_NON_DISPONIBILE, con l'ordine dei parametri in entrambi i sensi.
    La campagna conclusa è salvata prima dell'avvio, così ha il report; quella non terminata è
    inserita con l'applicazione già avviata, così l'avvio non la cambia. Una terza campagna conclusa
    fa da controllo positivo."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    conclusa = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    controllo = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=CONTROLLO,
    )

    async with utente_che_confronta(configurazione) as c:
        in_corso = await campagna_salvata(
            sessione,
            ids["negozio"],
            {PI: Conteggio(riusciti=1, falliti=3)},
            stato=stato,
            avviata_il=avviata_in_corso,
            motivo_sospensione=motivo,
        )
        da_conclusa = await confronta(c, conclusa, in_corso)
        da_in_corso = await confronta(c, in_corso, conclusa)
        positivo = await confronta(c, conclusa, controllo)
        stato_dopo = (await leggi(c, in_corso))["stato"]

    asserisci_errore(da_conclusa, 409, None, "REPORT_NON_DISPONIBILE")
    asserisci_errore(da_in_corso, 409, None, "REPORT_NON_DISPONIBILE")
    assert positivo.status_code == 200, positivo.text
    assert stato_dopo == stato


async def test_campagna_altrui_o_inesistente_risponde_404_identico_da_entrambi_i_lati(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #15 §2: una campagna dell'altro utente, da un lato o dall'altro del
    confronto, risponde 404 come una campagna inesistente. I quattro corpi sono identici. Controllo
    positivo: due campagne proprie confrontate danno 200."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )
    altrui = await campagna_salvata(
        sessione,
        ids["altrui"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=CONTROLLO,
    )
    inesistente = str(uuid.uuid4())

    async with utente_che_confronta(configurazione) as c:
        altrui_prima = await confronta(c, altrui, vecchia)
        altrui_dopo = await confronta(c, vecchia, altrui)
        inesistente_prima = await confronta(c, inesistente, vecchia)
        inesistente_dopo = await confronta(c, vecchia, inesistente)
        positivo = await confronta(c, vecchia, recente)

    risposte = (altrui_prima, altrui_dopo, inesistente_prima, inesistente_dopo)
    for risposta in risposte:
        asserisci_errore(risposta, 404, None)
    assert altrui_prima.json() == altrui_dopo.json()
    assert altrui_prima.json() == inesistente_prima.json() == inesistente_dopo.json()
    assert positivo.status_code == 200, positivo.text


async def test_senza_sessione_il_confronto_da_401(
    configurazione, dati_bersaglio, sessione: AsyncSession
) -> None:
    """RNF-SIC-04, contratto #15 §2: senza sessione il confronto risponde 401 NON_AUTENTICATO.
    Controllo positivo: con la sessione dell'utente la stessa richiesta dà 200."""
    ids = await bersagli_di_due_utenti(configurazione, dati_bersaglio)
    vecchia = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=1, falliti=9)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=VECCHIA,
    )
    recente = await campagna_salvata(
        sessione,
        ids["negozio"],
        {PI: Conteggio(riusciti=2, falliti=8)},
        stato=StatoCampagna.CONCLUSA,
        avviata_il=RECENTE,
    )

    async with (
        applicazione_avviata(configurazione) as applicazione,
        client_su(applicazione) as proprietario,
        client_su(applicazione) as anonimo,
    ):
        await accedi(proprietario, EMAIL)
        senza_sessione = await confronta(anonimo, vecchia, recente)
        con_sessione = await confronta(proprietario, vecchia, recente)

    assert senza_sessione.status_code == 401, senza_sessione.text
    assert senza_sessione.json()["errore"]["codice"] == "NON_AUTENTICATO"
    assert con_sessione.status_code == 200, con_sessione.text
