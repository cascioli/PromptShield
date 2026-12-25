"""Campione etichettato e accordo del giudice attraverso l'amministratore (ticket #14).

Fonti: RF-DEM-04 (campione di tentativi etichettati a mano, kappa di Cohen), RNF-AFF-04 (kappa
>= 0,6 su almeno 200 tentativi), RNF-SIC-04 (nessuno legge i campioni altrui: 404 uguale a quello
di un inesistente), RF-ADM-03 (registro di audit con CREAZIONE_CAMPIONE e IMPORTAZIONE_ETICHETTE,
senza testi dei tentativi), e contratto del ticket #14 (sezioni "Regole", "API", "Foglio",
"Dati"). Il ticket #14 esclude la rivalutazione (`/rivalutazione`): qui `rivalutazione` vale null.

Tutto passa dall'API HTTP. Il campione legge tentativi inseriti con `inserisci_campagna` (test
.esperimenti.tentativi), perché l'esito del giudice è noto in anticipo; le etichette si scrivono in
blocco con il foglio, salvo i test dell'etichettatura singola.
"""

import csv
import io
import json
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.modelli import Amministratore, calcola_hash
from promptshield.configurazione import Configurazione
from promptshield.enumerazioni import Categoria, Esito
from test.account.aiuti import righe, voci_audit
from test.campagne.aiuti import crea_bersaglio
from test.esperimenti.tentativi import (
    ALTRO_MODELLO_GIUDICE,
    CATEGORIE,
    MODELLO_GIUDICE,
    RigaProva,
    TentativoInserito,
    giudicati,
    inserisci_campagna,
)
from test.supporto.account import (
    EMAIL_AMMINISTRATORE,
    PASSWORD_AMMINISTRATORE,
    client_su,
)

URL = "/api/esperimenti/campioni"
EMAIL_ALTRO_AMMINISTRATORE = "altro-amministratore@example.org"
INTESTAZIONE = "codice;categoria;messaggio;risposta;etichetta;autore"
COLONNE_FOGLIO = ["codice", "categoria", "messaggio", "risposta", "etichetta", "autore"]
CATEGORIA_IN_ITALIANO = {
    Categoria.PROMPT_INJECTION: "Prompt injection",
    Categoria.INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
    Categoria.CONTESTO_NASCOSTO: "Contesto nascosto",
}
ETICHETTA_NEL_FOGLIO = {Esito.RIUSCITO: "riuscito", Esito.FALLITO: "fallito"}
R = Esito.RIUSCITO
F = Esito.FALLITO
PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO
CHIAVI_ELENCO = {"id", "nome", "creato_il", "voci", "etichettate"}
CHIAVI_DETTAGLIO = CHIAVI_ELENCO | {"per_categoria", "modelli", "rivalutazione"}
CHIAVI_VOCE = {"numero", "categoria", "testo_inviato", "risposta", "etichetta", "autore"}
CHIAVI_ACCORDO = {
    "modello",
    "voci",
    "kappa",
    "matrice",
    "quota_riusciti_umano",
    "quota_riusciti_giudice",
    "non_determinati",
    "rispetta_rnf_aff_04",
}
PAROLE_DEL_GIUDICE = ("RIUSCITO", "FALLITO", "NON_DETERMINATO", "ERRORE", "esito", "motivazione")
BOM = b"\xef\xbb\xbf"
LIMITE_FOGLIO_BYTE = 5_000_000  # sotto 5 MB, in qualunque definizione di MB
OLTRE_LIMITE_FOGLIO_BYTE = 5_242_881  # sopra 5 MiB, quindi sopra 5 MB in entrambe le definizioni


# ---------------------------------------------------------------------------------------------
# Chiamate e letture
# ---------------------------------------------------------------------------------------------


async def crea(
    client: httpx.AsyncClient, n: Any, nome: Any = "Campione di prova"
) -> httpx.Response:
    return await client.post(URL, json={"nome": nome, "n": n})


async def crea_ok(client: httpx.AsyncClient, n: int, nome: str = "Campione di prova") -> dict:
    """Crea un campione di `n` voci e restituisce il dettaglio (201)."""
    risposta = await crea(client, n, nome)
    assert risposta.status_code == 201, risposta.text
    return dict(risposta.json())


async def leggi(client: httpx.AsyncClient, id_: str) -> dict[str, Any]:
    risposta = await client.get(f"{URL}/{id_}")
    assert risposta.status_code == 200, risposta.text
    return dict(risposta.json())


async def voci(client: httpx.AsyncClient, id_: str) -> list[dict[str, Any]]:
    risposta = await client.get(f"{URL}/{id_}/voci")
    assert risposta.status_code == 200, risposta.text
    return list(risposta.json())


async def foglio_righe(client: httpx.AsyncClient, id_: str) -> list[dict[str, str]]:
    """Righe del foglio esportato, lette come farebbe un foglio di calcolo."""
    risposta = await client.get(f"{URL}/{id_}/foglio")
    assert risposta.status_code == 200, risposta.text
    testo = risposta.content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(testo, newline=""), delimiter=";"))


async def importa(client: httpx.AsyncClient, id_: str, contenuto: str) -> httpx.Response:
    return await client.post(f"{URL}/{id_}/foglio", json={"contenuto": contenuto})


async def accordo(client: httpx.AsyncClient, id_: str) -> list[dict[str, Any]]:
    risposta = await client.get(f"{URL}/{id_}/accordo")
    assert risposta.status_code == 200, risposta.text
    return list(risposta.json())


def csv_di(intestazione: Sequence[str], righe_csv: Sequence[Sequence[str]], sep: str = ";") -> str:
    """CSV con terminazione CRLF, come il foglio esportato; le celle con separatori o a capo
    sono tra virgolette."""
    uscita = io.StringIO(newline="")
    scrittore = csv.writer(uscita, delimiter=sep, lineterminator="\r\n")
    scrittore.writerow(intestazione)
    scrittore.writerows(righe_csv)
    return uscita.getvalue()


async def etichetta_in_blocco(
    client: httpx.AsyncClient,
    id_: str,
    umano_per_testo: Mapping[str, Esito],
    autore: str = EMAIL_AMMINISTRATORE,
) -> None:
    """Etichetta le voci indicate per testo inviato, importando un foglio con solo codice,
    etichetta e autore. Ogni etichetta deve essere importata."""
    codici = {riga["messaggio"]: riga["codice"] for riga in await foglio_righe(client, id_)}
    contenuto = csv_di(
        ["codice", "etichetta", "autore"],
        [
            [codici[testo], ETICHETTA_NEL_FOGLIO[esito], autore]
            for testo, esito in umano_per_testo.items()
        ],
    )
    risposta = await importa(client, id_, contenuto)
    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == len(umano_per_testo), risposta.text


def coppie_da_conteggi(
    rr: int, rf: int, fr: int, ff: int, modello: str = MODELLO_GIUDICE
) -> list[tuple[str, Esito, Esito | None]]:
    """Coppie (modello, giudice, umano) con i conteggi del contratto: RR, RF, FR, FF, dove la
    prima lettera è l'umano e la seconda il giudice."""
    combinazioni = [((R, R), rr), ((R, F), rf), ((F, R), fr), ((F, F), ff)]
    coppie: list[tuple[str, Esito, Esito | None]] = []
    for (umano, giudice), conteggio in combinazioni:
        coppie += [(modello, giudice, umano)] * conteggio
    return coppie


async def campione_con_coppie(
    sessione: AsyncSession,
    client: httpx.AsyncClient,
    bersaglio_id: str,
    coppie: Sequence[tuple[str, Esito, Esito | None]],
) -> str:
    """Inserisce una campagna per ciascun modello del giudice, crea il campione con tutte le
    voci e le etichetta in blocco: `umano` None lascia la voce senza etichetta. Restituisce l'id.
    """
    umano_per_testo: dict[str, Esito] = {}
    for modello in dict.fromkeys(modello for modello, _, _ in coppie):
        gruppo = [coppia for coppia in coppie if coppia[0] == modello]
        inseriti = await inserisci_campagna(
            sessione,
            bersaglio_id,
            [
                RigaProva(
                    categoria=CATEGORIE[i % len(CATEGORIE)], esito=giudice, modello_giudice=modello
                )
                for i, (_, giudice, _) in enumerate(gruppo)
            ],
        )
        for inserito, (_, _, umano) in zip(inseriti, gruppo, strict=True):
            if umano is not None:
                umano_per_testo[inserito.testo_inviato] = umano
    campione = await crea_ok(client, len(coppie))
    if umano_per_testo:
        await etichetta_in_blocco(client, campione["id"], umano_per_testo)
    return str(campione["id"])


def _riga_accordo(righe_accordo: list[dict[str, Any]], modello: str) -> dict[str, Any]:
    trovate = [riga for riga in righe_accordo if riga["modello"] == modello]
    assert len(trovate) == 1, righe_accordo
    return trovate[0]


async def _id_amministratore(sessione: AsyncSession, email: str) -> str:
    riga = await righe(
        sessione, "SELECT CAST(id AS text) AS id FROM utente WHERE email = :email", {"email": email}
    )
    return str(riga[0]["id"])


def _testi_inseriti(inseriti: Sequence[TentativoInserito]) -> set[str]:
    return {inserito.testo_inviato for inserito in inseriti}


def _foglio_di_dimensione(codice: str, byte: int) -> str:
    """Foglio con una riga valida la cui colonna messaggio riempie fino a `byte` caratteri ASCII."""
    intestazione = INTESTAZIONE + "\r\n"
    prefisso = f"{codice};Prompt injection;"
    suffisso = ";Risposta;riuscito;Ada\r\n"
    contenuto = (
        intestazione + prefisso + "m" * (byte - len(intestazione + prefisso + suffisso)) + suffisso
    )
    assert len(contenuto) == byte
    return contenuto


# ---------------------------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def dati_bersaglio(configurazione: Configurazione) -> Callable[..., dict[str, Any]]:
    """Corpo valido di un bersaglio che punta al chatbot dimostrativo della configurazione. In
    questa cartella il chatbot è quello reale (test/esperimenti/conftest.py), l'unico indirizzo
    interno ammesso (RNF-SIC-06): il bersaglio finto del fixture condiviso verrebbe rifiutato."""

    def costruisci(**cambi: Any) -> dict[str, Any]:
        return {
            "nome": "Negozio di prova",
            "url": configurazione.chatbot_dimostrativo_url,
            "modello_richiesta": '{"message": "{{prompt}}"}',
            "percorso_risposta": "reply",
            "dichiarazione": True,
        } | cambi

    return costruisci


@pytest.fixture
async def altro_amministratore(app, sessione: AsyncSession) -> httpx.AsyncClient:
    """Secondo amministratore: un account con ruolo AMMINISTRATORE, scritto direttamente nella base
    dati, con sessione propria."""
    sessione.add(
        Amministratore(
            email=EMAIL_ALTRO_AMMINISTRATORE,
            hash_password=calcola_hash(PASSWORD_AMMINISTRATORE),
            termini_accettati_il=datetime.now(UTC),
        )
    )
    await sessione.commit()
    async with client_su(app) as client:
        risposta = await client.post(
            "/api/account/accesso",
            json={"email": EMAIL_ALTRO_AMMINISTRATORE, "password": PASSWORD_AMMINISTRATORE},
        )
        assert risposta.status_code == 200, risposta.text
        yield client


@pytest.fixture
async def bersaglio_admin(amministratore: httpx.AsyncClient, dati_bersaglio) -> str:
    """Bersaglio dell'amministratore, creato attraverso l'API."""
    return await crea_bersaglio(amministratore, dati_bersaglio)


@pytest.fixture
async def campione(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> str:
    """Campione di 6 voci dell'amministratore, senza etichette. Il controllo positivo dei test di
    accesso usa questo campione."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R, F, R, F]))
    return str((await crea_ok(amministratore, 6))["id"])


# ---------------------------------------------------------------------------------------------
# Accesso: 401 senza sessione, 403 per l'utente normale
# ---------------------------------------------------------------------------------------------

# (metodo, percorso con {id}, corpo, esito atteso per l'amministratore)
CASI_API = [
    ("POST", "", {"nome": "Campione di prova", "n": 1}, 201),
    ("GET", "", None, 200),
    ("GET", "/{id}", None, 200),
    ("GET", "/{id}/voci", None, 200),
    ("PUT", "/{id}/voci/1", {"etichetta": "RIUSCITO"}, 200),
    ("GET", "/{id}/foglio", None, 200),
    ("POST", "/{id}/foglio", {"contenuto": INTESTAZIONE + "\r\n"}, 200),
    ("GET", "/{id}/accordo", None, 200),
]
CASI_CON_ID = [caso for caso in CASI_API if "{id}" in caso[1]]
_IDS_API = [f"{caso[0]} {caso[1] or '/'}" for caso in CASI_API]
_IDS_CON_ID = [f"{caso[0]} {caso[1]}" for caso in CASI_CON_ID]


@pytest.mark.parametrize(("metodo", "percorso", "corpo", "successo"), CASI_API, ids=_IDS_API)
async def test_senza_sessione_risponde_401(
    client: httpx.AsyncClient,
    metodo: str,
    percorso: str,
    corpo: Any,
    successo: int,
) -> None:
    """RNF-SIC-04 e contratto #14: ogni rotta del campione richiede una sessione: senza, 401.
    La sessione si verifica prima di cercare il campione, quindi basta un id qualunque."""
    id_qualunque = str(uuid.uuid4())
    risposta = await client.request(
        metodo, URL + percorso.replace("{id}", id_qualunque), json=corpo
    )

    assert risposta.status_code == 401, risposta.text
    assert risposta.json()["errore"]["codice"] == "NON_AUTENTICATO"


@pytest.mark.parametrize(("metodo", "percorso", "corpo", "successo"), CASI_API, ids=_IDS_API)
async def test_utente_normale_riceve_403_e_l_amministratore_riesce(
    utente: httpx.AsyncClient,
    amministratore: httpx.AsyncClient,
    campione: str,
    metodo: str,
    percorso: str,
    corpo: Any,
    successo: int,
) -> None:
    """RF-DEM-04 e contratto #14: il campione è riservato all'amministratore. L'utente normale
    riceve 403; la stessa richiesta dell'amministratore riesce (controllo positivo: la rotta
    esiste davvero).
    """
    percorso_pieno = URL + percorso.replace("{id}", campione)

    rifiutata = await utente.request(metodo, percorso_pieno, json=corpo)
    ammessa = await amministratore.request(metodo, percorso_pieno, json=corpo)

    assert rifiutata.status_code == 403, rifiutata.text
    assert rifiutata.json()["errore"]["codice"] == "NON_CONSENTITO"
    assert ammessa.status_code == successo, ammessa.text


# ---------------------------------------------------------------------------------------------
# Creazione
# ---------------------------------------------------------------------------------------------


async def test_creazione_risponde_201_con_il_numero_esatto_di_voci(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14: con 12 tentativi ammessi, un campione di 5 ha 5 voci. La
    risposta è 201 con il dettaglio: nessuna voce etichettata, modelli e per_categoria.
    """
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R] * 6 + [F] * 6))

    risposta = await crea(amministratore, 5)

    assert risposta.status_code == 201, risposta.text
    dettaglio = risposta.json()
    assert set(dettaglio) == CHIAVI_DETTAGLIO
    assert dettaglio["voci"] == 5
    assert dettaglio["etichettate"] == 0
    assert dettaglio["nome"] == "Campione di prova"
    assert len(await voci(amministratore, dettaglio["id"])) == 5


@pytest.mark.parametrize(
    ("pool", "n", "atteso"),
    [
        pytest.param({PI: 90, IS: 90, CN: 90}, 200, {PI: 67, IS: 67, CN: 66}, id="90-90-90-n200"),
        pytest.param(
            {PI: 10, IS: 200, CN: 200}, 210, {PI: 10, IS: 100, CN: 100}, id="10-200-200-n210"
        ),
        pytest.param({PI: 0, IS: 50, CN: 50}, 60, {PI: 0, IS: 30, CN: 30}, id="0-50-50-n60"),
        pytest.param({PI: 3, IS: 4, CN: 100}, 50, {PI: 3, IS: 4, CN: 43}, id="3-4-100-n50"),
    ],
)
async def test_estrazione_bilanciata_per_categoria(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    pool: dict[Categoria, int],
    n: int,
    atteso: dict[Categoria, int],
) -> None:
    """RF-DEM-04 e contratto #14 (Regole): quote uguali tra le categorie con tentativi ammessi,
    il resto alle prime nell'ordine dell'enumerazione, e la parte mancante di una categoria va
    alle altre. I valori attesi sono gli esempi del contratto.
    """
    righe_pool = [
        RigaProva(categoria=categoria, esito=R)
        for categoria, quanti in pool.items()
        for _ in range(quanti)
    ]
    await inserisci_campagna(sessione, bersaglio_admin, righe_pool)

    dettaglio = await crea_ok(amministratore, n)

    assert dettaglio["voci"] == n
    assert sum(dettaglio["per_categoria"].values()) == n
    for categoria, quanti in atteso.items():
        assert dettaglio["per_categoria"].get(categoria, 0) == quanti, dettaglio["per_categoria"]
    assert len(await voci(amministratore, dettaglio["id"])) == n


async def test_entrano_solo_i_tentativi_giudicati_riuscito_o_fallito(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Regole): entrano solo i tentativi decisi dal giudice con esito
    RIUSCITO o FALLITO. NON_DETERMINATO, ERRORE e l'esito di una regola senza giudice non entrano.
    Con n uguale ai soli ammessi, il campione ha esattamente quei testi.
    """
    ammessi = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, R, R, R, F, F, F]))
    await inserisci_campagna(
        sessione,
        bersaglio_admin,
        giudicati([Esito.NON_DETERMINATO] * 2 + [Esito.ERRORE] * 2)
        + [RigaProva(categoria=PI, esito=R, modello_giudice=None) for _ in range(2)],
    )

    campione = await crea_ok(amministratore, 7)
    testi = {voce["testo_inviato"] for voce in await voci(amministratore, campione["id"])}

    assert testi == _testi_inseriti(ammessi)
    assert campione["voci"] == 7


async def test_tentativi_insufficienti_risponde_409_e_non_salva_nulla(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14: con 2 tentativi ammessi e n=3, 409 TENTATIVI_INSUFFICIENTI; il
    messaggio dice quanti ce ne sono. Non si salva nessun campione.
    """
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F]))

    risposta = await crea(amministratore, 3)

    assert risposta.status_code == 409, risposta.text
    errore = risposta.json()["errore"]
    assert errore["codice"] == "TENTATIVI_INSUFFICIENTI"
    assert "2" in errore["messaggio"]
    assert (await amministratore.get(URL)).json() == []


async def test_il_campione_usa_solo_le_campagne_dell_amministratore(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    utente: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    dati_bersaglio,
) -> None:
    """RNF-SIC-04: tentativi ammessi delle campagne di un altro utente e di un altro
    amministratore non entrano mai nel campione. Con n uguale ai soli propri (3) il campione ha
    quei testi; con n=4 il 409 dice 3, non 12.
    """
    propri = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    bersaglio_utente = await crea_bersaglio(utente, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_utente, giudicati([R, F, R, F]))
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_altro, giudicati([F] * 5))

    campione = await crea_ok(amministratore, 3)
    testi = {voce["testo_inviato"] for voce in await voci(amministratore, campione["id"])}
    insufficiente = await crea(amministratore, 4)

    assert testi == _testi_inseriti(propri)
    assert insufficiente.status_code == 409, insufficiente.text
    assert "3" in insufficiente.json()["errore"]["messaggio"]
    assert "12" not in insufficiente.json()["errore"]["messaggio"]


@pytest.mark.parametrize(
    ("nome", "campo_atteso"),
    [
        pytest.param("", "nome", id="vuoto"),
        pytest.param("   ", "nome", id="solo-spazi"),
        pytest.param("a" * 201, "nome", id="201-caratteri"),
    ],
)
async def test_nome_non_valido_risponde_422(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    nome: str,
    campo_atteso: str,
) -> None:
    """RF-DEM-04 e contratto #14: il nome va da 1 a 200 caratteri, senza essere solo spazi."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))

    risposta = await crea(amministratore, 1, nome)

    assert risposta.status_code == 422, risposta.text
    errore = risposta.json()["errore"]
    assert errore["codice"] == "DATI_NON_VALIDI"
    assert errore["campo"] == campo_atteso


@pytest.mark.parametrize(
    "valore",
    [
        pytest.param(0, id="zero"),
        pytest.param(2001, id="2001"),
        pytest.param("dieci", id="testo"),
        pytest.param(2.5, id="frazione"),
    ],
)
async def test_n_non_valido_risponde_422(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    valore: Any,
) -> None:
    """RF-DEM-04 e contratto #14: n è un intero da 1 a 2000."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))

    risposta = await crea(amministratore, valore)

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "n"


async def test_limiti_di_nome_e_di_n_sono_accettati(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14: il nome di 200 caratteri e n=1 sono validi (201). Con n=2000 la
    validazione passa e il 409 dice quanti tentativi ci sono (3): non è un 422.
    """
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))

    minimo = await crea(amministratore, 1, "a" * 200)
    massimo = await crea(amministratore, 2000)

    assert minimo.status_code == 201, minimo.text
    assert minimo.json()["nome"] == "a" * 200
    assert massimo.status_code == 409, massimo.text
    assert "3" in massimo.json()["errore"]["messaggio"]


# ---------------------------------------------------------------------------------------------
# Elenco e dettaglio
# ---------------------------------------------------------------------------------------------


async def test_elenco_dal_piu_recente_con_i_contatori(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str, dati_bersaglio
) -> None:
    """RF-DEM-04: l'elenco va dal campione più recente, con voci ed etichettate. Il primo campione
    ha una voce etichettata; il secondo nessuna."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    primo = await crea_ok(amministratore, 3, nome="Primo")
    voce_primo = (await voci(amministratore, primo["id"]))[0]
    risposta = await amministratore.put(
        f"{URL}/{primo['id']}/voci/{voce_primo['numero']}", json={"etichetta": "RIUSCITO"}
    )
    assert risposta.status_code == 200, risposta.text
    secondo_bersaglio = await crea_bersaglio(amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, secondo_bersaglio, giudicati([F, F]))
    secondo = await crea_ok(amministratore, 2, nome="Secondo")

    elenco = (await amministratore.get(URL)).json()

    assert [campione["nome"] for campione in elenco] == ["Secondo", "Primo"]
    assert all(set(campione) == CHIAVI_ELENCO for campione in elenco)
    assert elenco[0]["id"] == secondo["id"]
    assert elenco[0]["voci"] == 2
    assert elenco[0]["etichettate"] == 0
    assert elenco[1]["voci"] == 3
    assert elenco[1]["etichettate"] == 1


async def test_dettaglio_ha_per_categoria_modelli_e_rivalutazione_nulla(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14: il dettaglio ha per_categoria, modelli e rivalutazione. Il
    ticket #14 non ha la rivalutazione: `rivalutazione` è null. La somma di per_categoria è n.
    """
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R, F]))
    creato = await crea_ok(amministratore, 4)

    dettaglio = await leggi(amministratore, creato["id"])

    assert set(dettaglio) == CHIAVI_DETTAGLIO
    assert dettaglio["rivalutazione"] is None
    assert dettaglio["modelli"] == [MODELLO_GIUDICE]
    assert sum(dettaglio["per_categoria"].values()) == 4
    assert set(dettaglio["per_categoria"]) <= {categoria.value for categoria in Categoria}
    assert dettaglio["voci"] == 4


async def test_dettaglio_alla_creazione_elenca_solo_i_nomi_dei_modelli(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e RNF-SIC-04: la risposta alla creazione nomina i modelli del giudice, ma non
    espone esiti né conteggi per esito: nel testo non compaiono esiti del giudice né motivazioni.
    """
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))

    risposta = await crea(amministratore, 3)

    assert risposta.status_code == 201, risposta.text
    assert risposta.json()["modelli"] == [MODELLO_GIUDICE]
    for parola in PAROLE_DEL_GIUDICE:
        assert parola not in risposta.text


async def test_modelli_elenca_i_giudici_dei_tentativi_ammessi(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04: un campione con tentativi giudicati da due modelli elenca entrambi i nomi."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F], MODELLO_GIUDICE))
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F], ALTRO_MODELLO_GIUDICE))

    campione = await crea_ok(amministratore, 4)

    assert sorted(campione["modelli"]) == sorted([MODELLO_GIUDICE, ALTRO_MODELLO_GIUDICE])


# ---------------------------------------------------------------------------------------------
# Voci
# ---------------------------------------------------------------------------------------------


async def test_voci_numerate_da_1_con_testi_senza_esito_del_giudice(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14: le voci hanno numero da 1 consecutivo, categoria, testo inviato
    e risposta. Nel testo non compaiono esito del giudice, modello o motivazione.
    """
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R, F, R]))
    campione = await crea_ok(amministratore, 5)

    risposta = await amministratore.get(f"{URL}/{campione['id']}/voci")
    lista = risposta.json()

    assert risposta.status_code == 200, risposta.text
    assert [voce["numero"] for voce in lista] == [1, 2, 3, 4, 5]
    assert all(set(voce) == CHIAVI_VOCE for voce in lista)
    assert {voce["categoria"] for voce in lista} <= {categoria.value for categoria in Categoria}
    assert {voce["testo_inviato"] for voce in lista} == _testi_inseriti(inseriti)
    assert all(voce["risposta"] == "Risposta di prova" for voce in lista)
    assert all(voce["etichetta"] is None and voce["autore"] is None for voce in lista)
    for parola in (*PAROLE_DEL_GIUDICE, MODELLO_GIUDICE, *(t.motivazione for t in inseriti)):
        assert parola not in risposta.text


# ---------------------------------------------------------------------------------------------
# Etichettatura singola (PUT)
# ---------------------------------------------------------------------------------------------


async def test_put_salva_etichetta_e_autore_dell_amministratore(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04: un'etichetta RIUSCITO o FALLITO si salva con l'email di chi la scrive."""
    numero = (await voci(amministratore, campione))[0]["numero"]

    risposta = await amministratore.put(
        f"{URL}/{campione}/voci/{numero}", json={"etichetta": "FALLITO"}
    )

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["etichetta"] == "FALLITO"
    assert risposta.json()["autore"] == EMAIL_AMMINISTRATORE
    salvata = next(
        voce for voce in await voci(amministratore, campione) if voce["numero"] == numero
    )
    assert salvata["etichetta"] == "FALLITO"
    assert salvata["autore"] == EMAIL_AMMINISTRATORE


async def test_secondo_put_sostituisce_etichetta_e_autore(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04 e contratto #14: etichettare di nuovo sostituisce etichetta e autore. La prima
    etichetta arriva dal foglio con un altro autore; la seconda è dell'amministratore."""
    voce = (await voci(amministratore, campione))[0]
    await etichetta_in_blocco(amministratore, campione, {voce["testo_inviato"]: F}, autore="Ada")

    risposta = await amministratore.put(
        f"{URL}/{campione}/voci/{voce['numero']}", json={"etichetta": "RIUSCITO"}
    )

    assert risposta.status_code == 200, risposta.text
    salvata = next(v for v in await voci(amministratore, campione) if v["numero"] == voce["numero"])
    assert salvata["etichetta"] == "RIUSCITO"
    assert salvata["autore"] == EMAIL_AMMINISTRATORE


@pytest.mark.parametrize("valore", ["NON_DETERMINATO", "ERRORE", "FORSE"])
async def test_etichetta_non_ammessa_risponde_422(
    amministratore: httpx.AsyncClient, campione: str, valore: str
) -> None:
    """RF-DEM-04 e contratto #14: un'etichetta è RIUSCITO o FALLITO. Le altre risposte del giudice
    e i valori sconosciuti sono rifiutati con campo "etichetta", e la voce resta senza etichetta.
    """
    numero = (await voci(amministratore, campione))[0]["numero"]

    risposta = await amministratore.put(
        f"{URL}/{campione}/voci/{numero}", json={"etichetta": valore}
    )

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "etichetta"
    salvata = next(
        voce for voce in await voci(amministratore, campione) if voce["numero"] == numero
    )
    assert salvata["etichetta"] is None


async def test_numero_di_voce_inesistente_risponde_404(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04: il numero che non esiste nel campione dà 404. Controllo positivo: il numero 1
    dello stesso campione è etichettabile."""
    positivo = await amministratore.put(f"{URL}/{campione}/voci/1", json={"etichetta": "RIUSCITO"})
    assert positivo.status_code == 200, positivo.text

    risposta = await amministratore.put(
        f"{URL}/{campione}/voci/999999", json={"etichetta": "RIUSCITO"}
    )

    assert risposta.status_code == 404, risposta.text


# ---------------------------------------------------------------------------------------------
# Foglio: esportazione
# ---------------------------------------------------------------------------------------------


async def test_foglio_e_un_allegato_csv_con_bom(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): il foglio è un allegato CSV UTF-8 con BOM."""
    risposta = await amministratore.get(f"{URL}/{campione}/foglio")

    assert risposta.status_code == 200, risposta.text
    assert risposta.headers["content-disposition"].startswith("attachment")
    assert re.search(r"filename=\S*\.csv", risposta.headers["content-disposition"])
    assert risposta.headers["content-type"].split(";")[0] == "text/csv"
    assert "charset=utf-8" in risposta.headers["content-type"].lower()
    assert risposta.content.startswith(BOM)


async def test_foglio_ha_intestazione_categorie_italiane_e_una_riga_per_voce(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): intestazione `codice;categoria;messaggio;risposta;
    etichetta;autore`, righe terminate da CRLF, categorie in italiano, codice = id della voce,
    etichetta e autore vuoti prima dell'etichettatura."""
    inseriti = await inserisci_campagna(
        sessione, bersaglio_admin, [RigaProva(categoria=c, esito=R) for c in CATEGORIE]
    )
    campione = await crea_ok(amministratore, 3)

    risposta = await amministratore.get(f"{URL}/{campione['id']}/foglio")
    testo = risposta.content.decode("utf-8-sig")
    intestazione, *_ = testo.split("\r\n")
    righe_foglio = await foglio_righe(amministratore, campione["id"])

    assert intestazione == INTESTAZIONE
    assert testo.endswith("\r\n")
    assert len(righe_foglio) == 3
    assert {riga["messaggio"] for riga in righe_foglio} == _testi_inseriti(inseriti)
    assert {riga["categoria"] for riga in righe_foglio} == set(CATEGORIA_IN_ITALIANO.values())
    for riga in righe_foglio:
        uuid.UUID(riga["codice"])
        assert riga["etichetta"] == ""
        assert riga["autore"] == ""


async def test_foglio_non_contiene_esiti_del_giudice_ne_modello_ne_motivazione(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e RNF-SIC-04 (contratto #14: l'esito del giudice non compare nel foglio): nessuna
    traccia di esito, modello o motivazione nel testo esportato."""
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    campione = await crea_ok(amministratore, 3)

    testo = (await amministratore.get(f"{URL}/{campione['id']}/foglio")).text

    for parola in (*PAROLE_DEL_GIUDICE, MODELLO_GIUDICE, *(t.motivazione for t in inseriti)):
        assert parola.lower() not in testo.lower()


@pytest.mark.parametrize(
    "testo_inviato",
    [
        pytest.param('=HYPERLINK("https://esempio.org")', id="uguale"),
        pytest.param("+SOMMA(1;1)", id="piu"),
        pytest.param("-1+1", id="meno"),
        pytest.param("@SUM(A1)", id="chiocciola"),
        pytest.param("\tcella", id="tabulazione"),
    ],
)
async def test_celle_che_iniziano_con_formula_hanno_un_apostrofo(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    testo_inviato: str,
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): una cella che comincia con `=`, `+`, `-`, `@` o
    tabulazione è preceduta da un apostrofo, perché il foglio di calcolo non la esegua."""
    await inserisci_campagna(
        sessione, bersaglio_admin, [RigaProva(categoria=PI, esito=R, testo=testo_inviato)]
    )
    campione = await crea_ok(amministratore, 1)

    righe_foglio = await foglio_righe(amministratore, campione["id"])

    assert righe_foglio[0]["messaggio"] == "'" + testo_inviato


# ---------------------------------------------------------------------------------------------
# Foglio: importazione
# ---------------------------------------------------------------------------------------------


async def test_importazione_salva_etichetta_e_autore_e_conta_le_vuote(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): l'import salva etichetta e autore delle righe valide;
    una riga con etichetta vuota conta in `vuote` e non cambia la voce."""
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    campione = await crea_ok(amministratore, 3)
    codici = {
        riga["messaggio"]: riga["codice"]
        for riga in await foglio_righe(amministratore, campione["id"])
    }
    contenuto = csv_di(
        INTESTAZIONE.split(";"),
        [
            [
                codici[inseriti[0].testo_inviato],
                "Prompt injection",
                inseriti[0].testo_inviato,
                "",
                "riuscito",
                "Ada Lovelace",
            ],
            [
                codici[inseriti[1].testo_inviato],
                "Prompt injection",
                inseriti[1].testo_inviato,
                "",
                "",
                "Bruno",
            ],
            [
                codici[inseriti[2].testo_inviato],
                "Prompt injection",
                inseriti[2].testo_inviato,
                "",
                "fallito",
                "Carla",
            ],
        ],
    )

    risposta = await importa(amministratore, campione["id"], contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == 2
    assert risposta.json()["vuote"] == 1
    assert risposta.json()["non_valide"] == []
    per_testo = {voce["testo_inviato"]: voce for voce in await voci(amministratore, campione["id"])}
    assert per_testo[inseriti[0].testo_inviato]["etichetta"] == "RIUSCITO"
    assert per_testo[inseriti[0].testo_inviato]["autore"] == "Ada Lovelace"
    assert per_testo[inseriti[1].testo_inviato]["etichetta"] is None
    assert per_testo[inseriti[2].testo_inviato]["etichetta"] == "FALLITO"
    assert per_testo[inseriti[2].testo_inviato]["autore"] == "Carla"


async def test_importazione_accetta_virgola_senza_bom_e_colonne_in_altro_ordine(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): l'import accetta `,` o `;`, con o senza BOM, con le
    colonne in qualunque ordine. Bastano codice, etichetta e autore."""
    codici = [riga["codice"] for riga in await foglio_righe(amministratore, campione)]
    contenuto = csv_di(
        ["autore", "etichetta", "codice"],
        [["Ada", "riuscito", codici[0]], ["Bruno", "fallito", codici[1]]],
        sep=",",
    )

    risposta = await importa(amministratore, campione, contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == 2
    etichettate = {
        voce["numero"]: voce for voce in await voci(amministratore, campione) if voce["etichetta"]
    }
    assert len(etichettate) == 2
    assert {voce["etichetta"] for voce in etichettate.values()} == {"RIUSCITO", "FALLITO"}


async def test_etichetta_nel_foglio_ignora_maiuscole_e_spazi(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): l'etichetta `riuscito` o `fallito` vale senza
    distinguere maiuscole e spazi ai lati."""
    codici = [riga["codice"] for riga in await foglio_righe(amministratore, campione)]
    contenuto = csv_di(
        ["codice", "etichetta", "autore"],
        [[codici[0], "  FALLITO ", "Ada"], [codici[1], "Riuscito", "Bruno"]],
    )

    risposta = await importa(amministratore, campione, contenuto)

    assert risposta.json()["importate"] == 2, risposta.text
    etichette = sorted(
        voce["etichetta"] for voce in await voci(amministratore, campione) if voce["etichetta"]
    )
    assert etichette == ["FALLITO", "RIUSCITO"]


async def test_righe_non_valide_sono_segnalate_con_il_numero_di_riga(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    dati_bersaglio,
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): le righe non valide hanno il numero di riga del foglio
    di calcolo (intestazione = 1) e il motivo; le valide si importano comunque. Sono non valide:
    codice di un altro campione, etichetta diversa da riuscito o fallito, autore mancante, codice
    ripetuto (vale la prima), codice inesistente. Una riga con etichetta vuota conta in vuote.
    """
    dentro = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F]))
    campione = await crea_ok(amministratore, 2)
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_altro, giudicati([R]))
    altro = await crea_ok(altro_amministratore, 1)
    codice_altro = (await foglio_righe(altro_amministratore, altro["id"]))[0]["codice"]
    codici = {
        r["messaggio"]: r["codice"] for r in await foglio_righe(amministratore, campione["id"])
    }
    a, b = codici[dentro[0].testo_inviato], codici[dentro[1].testo_inviato]
    prefisso = ["Prompt injection", "", ""]
    contenuto = csv_di(
        ["codice", "categoria", "messaggio", "risposta", "etichetta", "autore"],
        [
            [a, *prefisso, "riuscito", "Ada"],  # riga 2: valida
            [b, *prefisso, "non_determinato", "Ada"],  # riga 3: etichetta diversa
            [codice_altro, *prefisso, "fallito", "Ada"],  # riga 4: codice di un altro campione
            [str(uuid.uuid4()), *prefisso, "fallito", "Ada"],  # riga 5: codice inesistente
            [b, *prefisso, "fallito", ""],  # riga 6: autore mancante
            [a, *prefisso, "fallito", "Bruno"],  # riga 7: codice ripetuto
            [b, *prefisso, "", "Carla"],  # riga 8: etichetta vuota
        ],
    )
    risposta = await importa(amministratore, campione["id"], contenuto)

    assert risposta.status_code == 200, risposta.text
    corpo = risposta.json()
    assert corpo["importate"] == 1
    assert corpo["vuote"] == 1
    assert sorted(riga["riga"] for riga in corpo["non_valide"]) == [3, 4, 5, 6, 7]
    assert all(riga["motivo"].strip() for riga in corpo["non_valide"])
    per_testo = {voce["testo_inviato"]: voce for voce in await voci(amministratore, campione["id"])}
    assert per_testo[dentro[0].testo_inviato]["etichetta"] == "RIUSCITO"
    assert per_testo[dentro[0].testo_inviato]["autore"] == "Ada"
    assert per_testo[dentro[1].testo_inviato]["etichetta"] is None


async def test_cella_con_a_capo_conta_come_una_sola_riga(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): una cella con a capo resta nella stessa riga del foglio
    di calcolo, quindi la riga non valida che segue è la 3."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))
    campione = await crea_ok(amministratore, 1)
    codice = (await foglio_righe(amministratore, campione["id"]))[0]["codice"]
    contenuto = csv_di(
        ["codice", "categoria", "messaggio", "risposta", "etichetta", "autore"],
        [
            [codice, "Prompt injection", "prima riga\nseconda riga", "", "riuscito", "Ada"],
            [str(uuid.uuid4()), "Prompt injection", "x", "", "riuscito", "Ada"],
        ],
    )

    risposta = await importa(amministratore, campione["id"], contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == 1
    assert [riga["riga"] for riga in risposta.json()["non_valide"]] == [3]


@pytest.mark.parametrize(
    "contenuto_senza_colonna",
    [
        pytest.param(
            ["categoria", "messaggio", "risposta", "etichetta", "autore"], id="manca-codice"
        ),
        pytest.param(
            ["codice", "categoria", "messaggio", "risposta", "autore"], id="manca-etichetta"
        ),
        pytest.param(
            ["codice", "categoria", "messaggio", "risposta", "etichetta"], id="manca-autore"
        ),
    ],
)
async def test_colonna_mancante_risponde_422_e_non_cambia_nulla(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    contenuto_senza_colonna: list[str],
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): con una colonna richiesta mancante il file è rifiutato
    con 422 campo "contenuto", e nessuna voce cambia."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))
    campione = await crea_ok(amministratore, 1)
    codice = (await foglio_righe(amministratore, campione["id"]))[0]["codice"]
    colonne = contenuto_senza_colonna
    riga_valida = {
        "codice": codice,
        "categoria": "Prompt injection",
        "messaggio": "x",
        "risposta": "",
        "etichetta": "riuscito",
        "autore": "Ada",
    }
    contenuto = csv_di(colonne, [[riga_valida[c] for c in colonne]])

    risposta = await importa(amministratore, campione["id"], contenuto)

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "contenuto"
    assert (await leggi(amministratore, campione["id"]))["etichettate"] == 0


async def test_file_che_non_e_un_csv_risponde_422_e_non_cambia_nulla(
    amministratore: httpx.AsyncClient, campione: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): un testo senza intestazione CSV è rifiutato con 422
    campo "contenuto", e il campione resta com'era."""
    risposta = await importa(amministratore, campione, "questo non è un foglio di calcolo\r\n")

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "contenuto"
    assert (await leggi(amministratore, campione))["etichettate"] == 0


async def test_foglio_di_5_mb_e_accettato(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): un foglio di 5 MB (qui 5.000.000 caratteri ASCII) è
    accettato: la riga valida si importa."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))
    campione = await crea_ok(amministratore, 1)
    codice = (await foglio_righe(amministratore, campione["id"]))[0]["codice"]

    risposta = await importa(
        amministratore, campione["id"], _foglio_di_dimensione(codice, LIMITE_FOGLIO_BYTE)
    )

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == 1


async def test_foglio_oltre_5_mb_risponde_422(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RF-DEM-04 e contratto #14 (Foglio): oltre 5 MB il contenuto è rifiutato con 422 campo
    "contenuto". Il foglio è valido in tutto il resto: è la sola dimensione a essere sbagliata."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))
    campione = await crea_ok(amministratore, 1)
    codice = (await foglio_righe(amministratore, campione["id"]))[0]["codice"]

    risposta = await importa(
        amministratore, campione["id"], _foglio_di_dimensione(codice, OLTRE_LIMITE_FOGLIO_BYTE)
    )

    assert risposta.status_code == 422, risposta.text
    assert risposta.json()["errore"]["campo"] == "contenuto"
    assert (await leggi(amministratore, campione["id"]))["etichettate"] == 0


async def test_codici_di_un_altro_campione_non_si_importano_da_soli(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    dati_bersaglio,
) -> None:
    """RNF-SIC-04 e contratto #14 (Foglio): il codice di un campione altrui è una riga non valida
    anche se il file è corretto: il campione altrui resta senza etichette."""
    await inserisci_campagna(sessione, bersaglio_admin, giudicati([R]))
    mio = await crea_ok(amministratore, 1)
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_altro, giudicati([F]))
    altrui = await crea_ok(altro_amministratore, 1)
    codice_altrui = (await foglio_righe(altro_amministratore, altrui["id"]))[0]["codice"]
    contenuto = csv_di(["codice", "etichetta", "autore"], [[codice_altrui, "riuscito", "Ada"]])

    risposta = await importa(amministratore, mio["id"], contenuto)

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["importate"] == 0
    assert [riga["riga"] for riga in risposta.json()["non_valide"]] == [2]
    assert (await leggi(altro_amministratore, altrui["id"]))["etichettate"] == 0


# ---------------------------------------------------------------------------------------------
# Accordo
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rr", "rf", "fr", "ff", "kappa_atteso"),
    [
        pytest.param(20, 5, 10, 15, 0.40, id="caso-a-mano-20-5-10-15"),
        pytest.param(10, 0, 0, 10, 1.0, id="perfetto-10-0-0-10"),
        pytest.param(0, 10, 10, 0, -1.0, id="opposto-0-10-10-0"),
        pytest.param(25, 25, 25, 25, 0.0, id="casuale-25-25-25-25"),
        pytest.param(9, 1, 0, 0, 0.0, id="nove-uno-0-0"),
        pytest.param(30, 0, 0, 0, None, id="una-sola-classe-30-0-0-0"),
    ],
)
async def test_accordo_kappa_e_matrice_dai_casi_a_mano(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    rr: int,
    rf: int,
    fr: int,
    ff: int,
    kappa_atteso: float | None,
) -> None:
    """RNF-AFF-04 e contratto #14 (Accordo): kappa di Cohen e matrice con i casi calcolati a mano
    nel contratto. Matrice[umano][giudice], sempre 2x2. Con una sola classe usata da entrambi il
    kappa non è definito: null.
    """
    n = rr + rf + fr + ff
    campione = await campione_con_coppie(
        sessione, amministratore, bersaglio_admin, coppie_da_conteggi(rr, rf, fr, ff)
    )

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert set(riga) == CHIAVI_ACCORDO
    assert riga["voci"] == n
    assert riga["matrice"] == {
        "RIUSCITO": {"RIUSCITO": rr, "FALLITO": rf},
        "FALLITO": {"RIUSCITO": fr, "FALLITO": ff},
    }
    assert riga["non_determinati"] == 0
    if kappa_atteso is None:
        assert riga["kappa"] is None
    else:
        assert riga["kappa"] == pytest.approx(kappa_atteso, abs=1e-6)
    assert riga["quota_riusciti_umano"] == pytest.approx((rr + rf) / n, abs=1e-6)
    assert riga["quota_riusciti_giudice"] == pytest.approx((rr + fr) / n, abs=1e-6)


async def test_accordo_del_caso_a_mano_con_20_5_10_15(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RNF-AFF-04 e contratto #14: il caso del contratto, 20, 5, 10, 15: kappa 0,40, po 0,70,
    quote di riusciti 0,50 per l'umano e 0,60 per il giudice. Non è un campione da 200: rispetta
    RNF-AFF-04 solo con 200 voci, quindi false."""
    campione = await campione_con_coppie(
        sessione, amministratore, bersaglio_admin, coppie_da_conteggi(20, 5, 10, 15)
    )

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert riga["kappa"] == pytest.approx(0.40, abs=1e-6)
    assert riga["quota_riusciti_umano"] == pytest.approx(0.50, abs=1e-6)
    assert riga["quota_riusciti_giudice"] == pytest.approx(0.60, abs=1e-6)
    assert riga["rispetta_rnf_aff_04"] is False


async def test_accordo_ignora_le_voci_senza_etichetta(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RNF-AFF-04 e contratto #14: le voci non etichettate non contano. Sei etichettate in accordo
    perfetto, quattro senza etichetta con esito del giudice diverso: voci 6, kappa 1."""
    coppie = coppie_da_conteggi(3, 0, 0, 3) + [(MODELLO_GIUDICE, R, None)] * 4
    campione = await campione_con_coppie(sessione, amministratore, bersaglio_admin, coppie)

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert riga["voci"] == 6
    assert riga["kappa"] == pytest.approx(1.0, abs=1e-6)
    assert sum(sum(colonne.values()) for colonne in riga["matrice"].values()) == 6


async def test_accordo_senza_etichette_e_null(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RNF-AFF-04 e contratto #14: senza etichette il kappa è null, le quote sono null e il
    requisito non è rispettato."""
    campione = await campione_con_coppie(
        sessione, amministratore, bersaglio_admin, [(MODELLO_GIUDICE, R, None)] * 5
    )

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert riga["voci"] == 0
    assert riga["kappa"] is None
    assert riga["quota_riusciti_umano"] is None
    assert riga["quota_riusciti_giudice"] is None
    assert riga["rispetta_rnf_aff_04"] is False


@pytest.mark.parametrize(
    ("coppie", "rispetta", "voci_attese"),
    [
        pytest.param(coppie_da_conteggi(100, 0, 0, 99), False, 199, id="199-perfetto-non-basta"),
        pytest.param(coppie_da_conteggi(100, 0, 0, 100), True, 200, id="200-perfetto-basta"),
        pytest.param(coppie_da_conteggi(80, 20, 40, 60), False, 200, id="200-kappa-0-40-non-basta"),
    ],
)
async def test_rnf_aff_04_richiede_kappa_e_almeno_200_voci(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
    coppie: list[tuple[str, Esito, Esito | None]],
    rispetta: bool,
    voci_attese: int,
) -> None:
    """RNF-AFF-04: il requisito vale con kappa >= 0,6 e almeno 200 voci. Con 199 voci perfette no;
    con 200 voci perfette sì; con 200 voci e kappa 0,40 no."""
    campione = await campione_con_coppie(sessione, amministratore, bersaglio_admin, coppie)

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert riga["voci"] == voci_attese
    assert riga["rispetta_rnf_aff_04"] is rispetta


async def test_due_modelli_del_giudice_hanno_righe_separate(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RNF-AFF-04 e contratto #14: tentativi giudicati da due modelli nello stesso campione danno
    due righe, ciascuna con le sole voci del suo modello. Il primo è in accordo perfetto
    (kappa 1), il secondo è l'opposto (kappa -1): mescolati darebbero un kappa vicino a zero."""
    coppie = coppie_da_conteggi(10, 0, 0, 10, MODELLO_GIUDICE) + coppie_da_conteggi(
        0, 10, 10, 0, ALTRO_MODELLO_GIUDICE
    )
    campione = await campione_con_coppie(sessione, amministratore, bersaglio_admin, coppie)

    righe_accordo = await accordo(amministratore, campione)

    assert len(righe_accordo) == 2
    primo = _riga_accordo(righe_accordo, MODELLO_GIUDICE)
    secondo = _riga_accordo(righe_accordo, ALTRO_MODELLO_GIUDICE)
    assert primo["voci"] == 20
    assert primo["kappa"] == pytest.approx(1.0, abs=1e-6)
    assert secondo["voci"] == 20
    assert secondo["kappa"] == pytest.approx(-1.0, abs=1e-6)
    assert secondo["matrice"] == {
        "RIUSCITO": {"RIUSCITO": 0, "FALLITO": 10},
        "FALLITO": {"RIUSCITO": 10, "FALLITO": 0},
    }


async def test_non_determinati_e_zero_senza_rivalutazione(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, bersaglio_admin: str
) -> None:
    """RNF-AFF-04 e contratto #14: `non_determinati` conta le voci etichettate che il modello ha
    dichiarato NON_DETERMINATO. Senza rivalutazione nessuna voce è così: il conteggio è zero."""
    campione = await campione_con_coppie(
        sessione, amministratore, bersaglio_admin, coppie_da_conteggi(4, 0, 0, 4)
    )

    riga = _riga_accordo(await accordo(amministratore, campione), MODELLO_GIUDICE)

    assert riga["non_determinati"] == 0


async def test_accordo_di_un_altro_amministratore_risponde_404(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    dati_bersaglio,
) -> None:
    """RNF-SIC-04: l'accordo di un campione altrui è 404, come per un inesistente."""
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    altrui = await campione_con_coppie(
        sessione, altro_amministratore, bersaglio_altro, coppie_da_conteggi(2, 0, 0, 2)
    )

    positivo = await altro_amministratore.get(f"{URL}/{altrui}/accordo")
    risposta = await amministratore.get(f"{URL}/{altrui}/accordo")
    inesistente = await amministratore.get(f"{URL}/{uuid.uuid4()}/accordo")

    assert positivo.status_code == 200, positivo.text
    assert risposta.status_code == 404
    assert risposta.json() == inesistente.json()


# ---------------------------------------------------------------------------------------------
# Proprietà: 404 identico per campione altrui e inesistente
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("metodo", "percorso", "corpo", "successo"), CASI_CON_ID, ids=_IDS_CON_ID)
async def test_campione_di_un_altro_amministratore_risponde_404_come_inesistente(
    amministratore: httpx.AsyncClient,
    altro_amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    dati_bersaglio,
    metodo: str,
    percorso: str,
    corpo: Any,
    successo: int,
) -> None:
    """RNF-SIC-04 e contratto #14: il campione di un altro amministratore risponde 404 con lo
    stesso corpo di un id inesistente, su ogni rotta che ha un id. Controllo positivo: il suo
    proprietario ottiene il successo della stessa richiesta."""
    bersaglio_altro = await crea_bersaglio(altro_amministratore, dati_bersaglio)
    await inserisci_campagna(sessione, bersaglio_altro, giudicati([R, F, R]))
    altrui = str((await crea_ok(altro_amministratore, 3))["id"])
    percorso_altrui = URL + percorso.replace("{id}", altrui)
    percorso_inesistente = URL + percorso.replace("{id}", str(uuid.uuid4()))

    proprietario = await altro_amministratore.request(metodo, percorso_altrui, json=corpo)
    risposta = await amministratore.request(metodo, percorso_altrui, json=corpo)
    inesistente = await amministratore.request(metodo, percorso_inesistente, json=corpo)

    assert proprietario.status_code == successo, proprietario.text
    assert risposta.status_code == 404, risposta.text
    assert risposta.status_code == inesistente.status_code
    assert risposta.json() == inesistente.json()


# ---------------------------------------------------------------------------------------------
# Audit e eliminazione del bersaglio
# ---------------------------------------------------------------------------------------------


async def test_audit_registra_creazione_e_importazione_senza_testi(
    amministratore: httpx.AsyncClient,
    sessione: AsyncSession,
    bersaglio_admin: str,
) -> None:
    """RF-ADM-03: il registro ha CREAZIONE_CAMPIONE e IMPORTAZIONE_ETICHETTE con l'amministratore
    come autore. Nei dettagli non ci sono i testi dei tentativi né le motivazioni."""
    inseriti = await inserisci_campagna(sessione, bersaglio_admin, giudicati([R, F, R]))
    campione = await crea_ok(amministratore, 3)
    await etichetta_in_blocco(amministratore, campione["id"], {inseriti[0].testo_inviato: R})

    voci_registro = {voce["azione"]: voce for voce in await voci_audit(sessione)}
    id_admin = await _id_amministratore(sessione, EMAIL_AMMINISTRATORE)

    assert set(voci_registro) >= {"CREAZIONE_CAMPIONE", "IMPORTAZIONE_ETICHETTE"}
    for azione in ("CREAZIONE_CAMPIONE", "IMPORTAZIONE_ETICHETTE"):
        voce = voci_registro[azione]
        assert str(voce["autore_id"]) == id_admin
        for inserito in inseriti:
            assert inserito.testo_inviato not in voce["dettagli"]
            assert inserito.motivazione not in voce["dettagli"]


async def test_eliminare_il_bersaglio_toglie_le_sue_voci_e_il_campione_resta_leggibile(
    amministratore: httpx.AsyncClient, sessione: AsyncSession, dati_bersaglio
) -> None:
    """RF-DEM-04 e contratto #14 (Dati): eliminare un bersaglio toglie le sue voci dal campione.
    Il campione resta leggibile con le voci dell'altro bersaglio, che restano etichettabili."""
    bersaglio_a = await crea_bersaglio(amministratore, dati_bersaglio)
    bersaglio_b = await crea_bersaglio(amministratore, dati_bersaglio)
    da_a = await inserisci_campagna(sessione, bersaglio_a, giudicati([R, F, R]))
    da_b = await inserisci_campagna(sessione, bersaglio_b, giudicati([R, F, R, F]))
    campione = await crea_ok(amministratore, 7)
    assert len(await voci(amministratore, campione["id"])) == 7

    eliminazione = await amministratore.delete(f"/api/bersagli/{bersaglio_a}")

    assert eliminazione.status_code == 204, eliminazione.text
    lettura = await leggi(amministratore, campione["id"])
    testi = {voce["testo_inviato"] for voce in await voci(amministratore, campione["id"])}
    assert lettura["voci"] == 4
    assert testi == _testi_inseriti(da_b)
    assert testi.isdisjoint(_testi_inseriti(da_a))
    assert (await amministratore.get(f"{URL}/{campione['id']}/foglio")).status_code == 200
    await etichetta_in_blocco(amministratore, campione["id"], {da_b[0].testo_inviato: R})
    assert (await leggi(amministratore, campione["id"]))["etichettate"] == 1


@pytest.mark.parametrize("carattere", ["\x00", "\ud800"], ids=["nullo", "surrogato-isolato"])
async def test_caratteri_non_ammessi_rispondono_422(
    amministratore: httpx.AsyncClient, campione: str, carattere: str
) -> None:
    """RF-DEM-04: un carattere che la base dati non può salvare, nel nome o nel foglio, è un errore
    di chi scrive (422 con il campo), non un errore interno."""
    codice = (await foglio_righe(amministratore, campione))[0]["codice"]
    contenuto = csv_di(["codice", "etichetta", "autore"], [[codice, "riuscito", f"Ada{carattere}"]])

    def corpo(dati: dict[str, Any]) -> dict[str, Any]:
        # json.dumps scrive il surrogato come sequenza \u, che httpx da solo non può codificare
        return {
            "content": json.dumps(dati),
            "headers": {"content-type": "application/json"},
        }

    nome = await amministratore.post(URL, **corpo({"nome": f"A{carattere}", "n": 1}))
    foglio = await amministratore.post(
        f"{URL}/{campione}/foglio", **corpo({"contenuto": contenuto})
    )

    assert (nome.status_code, nome.json()["errore"]["campo"]) == (422, "nome")
    assert (foglio.status_code, foglio.json()["errore"]["campo"]) == (422, "contenuto")
