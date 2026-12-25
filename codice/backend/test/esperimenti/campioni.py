"""Aiuti condivisi dei test del campione etichettato (ticket #14): chiamate HTTP, letture del foglio
e del kappa, costruzione di campioni con etichette e giudizi noti in anticipo.

Usati da test_campioni.py e test_rivalutazione.py. I test passano dall'API HTTP.
"""

import csv
import io
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.enumerazioni import Categoria, Esito
from test.esperimenti.tentativi import (
    CATEGORIE,
    MODELLO_GIUDICE,
    RigaProva,
    inserisci_campagna,
)
from test.supporto.account import EMAIL_AMMINISTRATORE

URL = "/api/esperimenti/campioni"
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


def riga_accordo(righe_accordo: list[dict[str, Any]], modello: str) -> dict[str, Any]:
    trovate = [riga for riga in righe_accordo if riga["modello"] == modello]
    assert len(trovate) == 1, righe_accordo
    return trovate[0]
