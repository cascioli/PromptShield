"""Misura le prestazioni della piattaforma avviata con prove/prestazioni/compose.yaml.

I comandi completi sono in docs/prestazioni.md. Due misure:
    campagne  tre campagne Rapida con tre ripetizioni, una dopo l'altra (RNF-PRE-03)
    carico    20 utenti per 10 minuti con tre campagne in esecuzione (RNF-PRE-01)
"""

import argparse
import asyncio
import json
import os
import platform
import random
import re
import ssl
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from confronto_modelli.punteggio import percentile
from dotenv import dotenv_values
from esperimento import BERSAGLIO, CATEGORIE, Piattaforma
from misure import (
    Visita,
    in_byte,
    riassumi_campagne,
    riassumi_visite,
    sempre_in_corso,
    tempi_giudice,
)

CARTELLA = Path(__file__).parents[2]
SEMI = (42, 43, 44)
UTENTI = 20
PASSWORD = "una password lunga di prova"  # noqa: S105 - account finti, creati e usati solo qui
PAUSA_S = (1, 3)
"""Tempo tra una pagina e la successiva: i documenti non lo fissano."""


def esegui(*comando: str, ingresso: str | None = None) -> str:
    return subprocess.run(  # noqa: S603 - comandi fissi, scritti in questo file
        comando, input=ingresso, capture_output=True, text=True, check=True
    ).stdout


class Osservatore(threading.Thread):
    """Ogni 10 secondi annota memoria e processori dei container e degli altri programmi."""

    def __init__(self, progetto: str) -> None:
        super().__init__(daemon=True)
        self.campioni: list[dict[str, Any]] = []
        self._prefisso = f"{progetto}-"
        self._fine = threading.Event()

    def run(self) -> None:
        while not self._fine.is_set():
            self.campioni.append(self._campione())
            self._fine.wait(8)

    def ferma(self) -> dict[str, Any]:
        self._fine.set()
        self.join()
        piattaforma = [sum(c["memoria"].values()) for c in self.campioni]
        servizi = self.campioni[0]["memoria"]
        return {
            "memoria_massima_byte": max(piattaforma),
            "memoria_massima_per_servizio_byte": {
                s: max(c["memoria"].get(s, 0) for c in self.campioni) for s in servizi
            },
            "cpu_altri_container_max": max(c["cpu_altri_container"] for c in self.campioni),
            "cpu_altri_processi_max": max(c["cpu_altri_processi"] for c in self.campioni),
            "campioni": self.campioni,
        }

    def _campione(self) -> dict[str, Any]:
        righe = esegui(
            "docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"
        ).splitlines()
        cpu, memoria, altri = {}, {}, 0.0
        for nome, percentuale, uso in (riga.split("\t") for riga in righe):
            valore = float(percentuale.rstrip("%"))
            if nome.startswith(self._prefisso):
                servizio = nome.removeprefix(self._prefisso).removesuffix("-1")
                cpu[servizio] = valore
                memoria[servizio] = in_byte(uso.split(" / ")[0])
            else:
                altri += valore
        return {
            "ora": datetime.now(UTC).isoformat(),
            "cpu": cpu,
            "memoria": memoria,
            "cpu_altri_container": round(altri, 1),
            "cpu_altri_processi": self._altri_processi(),
            "carico": os.getloadavg(),
        }

    @staticmethod
    def _altri_processi() -> float:
        """Processi del computer diversi da questa misura e dalla macchina virtuale di Docker."""
        totale = 0.0
        for riga in esegui("ps", "-A", "-o", "pid=,%cpu=,comm=").splitlines():
            pid, percentuale, nome = riga.split(None, 2)
            if int(pid) != os.getpid() and not re.search("Virtualization|[Dd]ocker", nome):
                totale += float(percentuale.replace(",", "."))
        return round(totale, 1)


def ambiente(scelte: argparse.Namespace, env: dict[str, str | None]) -> dict[str, Any]:
    ollama = f"{env['COMPOSE_PROJECT_NAME']}-ollama-1"
    limiti = json.loads(esegui("docker", "inspect", ollama))[0]
    return {
        "data": datetime.now(UTC).isoformat(),
        "macchina": scelte.macchina,
        "sistema": platform.platform(),
        "commit": esegui("git", "rev-parse", "HEAD").strip(),
        "processori": limiti["HostConfig"]["CpusetCpus"],
        "modello_giudice": env["MODELLO_GIUDICE"],
        "modello_chatbot": env["MODELLO_CHATBOT"],
        "carico": os.getloadavg(),
        "comando": sys.argv[1:],
    }


def salva(uscita: Path, dati: dict[str, Any]) -> None:
    uscita.parent.mkdir(parents=True, exist_ok=True)
    uscita.write_text(json.dumps(dati, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def misura_campagne(scelte: argparse.Namespace) -> dict[str, Any]:
    env = dotenv_values(scelte.env)
    piattaforma = Piattaforma(env, scelte.certificato)
    prima = ambiente(scelte, env)
    bersaglio = piattaforma.chiedi("POST", "/bersagli", BERSAGLIO).json()["id"]
    osservatore = Osservatore(str(env["COMPOSE_PROJECT_NAME"]))
    osservatore.start()
    campagne, dettagli = [], []
    for seme in SEMI:
        dati = {
            "bersaglio_id": bersaglio,
            "categorie": CATEGORIE,
            "intensita": "RAPIDA",
            "ripetizioni": 3,
            "seme": seme,
        }
        campagna = piattaforma.chiedi("POST", "/campagne", dati).json()
        percorso = f"/campagne/{campagna['id']}"
        while campagna["stato"] in ("IN_CODA", "IN_CORSO"):
            time.sleep(5)
            campagna = piattaforma.chiedi("GET", percorso).json()
        tentativi = piattaforma.chiedi("GET", f"{percorso}/tentativi").json()
        campagne.append(campagna)
        dettagli.append(_tempi_campagna(campagna, tentativi))
        print(seme, campagna["stato"], json.dumps(dettagli[-1]["riassunto"]), flush=True)
    return {
        "ambiente_prima": prima,
        "ambiente_dopo": ambiente(scelte, env),
        "campagne": campagne,
        "tentativi": dettagli,
        "macchina_durante": osservatore.ferma(),
    }


def _tempi_campagna(campagna: dict[str, Any], tentativi: list[dict[str, Any]]) -> dict[str, Any]:
    chatbot = [t["durata_ms"] / 1000 for t in tentativi]
    giudice = tempi_giudice(tentativi, campagna["terminata_il"])
    esiti = [t["esito"] for t in tentativi]
    return {
        "riassunto": {
            "tentativi": len(tentativi),
            "esiti": {esito: esiti.count(esito) for esito in sorted(set(esiti))},
            "chatbot_mediana_s": percentile(chatbot, 50),
            "chatbot_p95_s": percentile(chatbot, 95),
            "valutati_dal_giudice": len(giudice),
            "giudice_mediana_s": percentile(giudice, 50) if giudice else None,
            "giudice_p95_s": percentile(giudice, 95) if giudice else None,
        },
        "tempi": [
            {k: t[k] for k in ("numero", "inviato_il", "durata_ms", "esito", "modello_giudice")}
            for t in tentativi
        ],
    }


class UtenteSimulato:
    """Un utente con la propria sessione, che apre le pagine come farebbe un browser."""

    def __init__(self, env: dict[str, str | None], certificato: Path, email: str) -> None:
        indirizzo = f"https://{env['NOME_HOST']}:{env['PORTA_HTTPS']}"
        self.email = email
        self.http = httpx.AsyncClient(
            base_url=indirizzo,
            verify=ssl.create_default_context(cafile=certificato),
            timeout=60,
            headers={"Origin": indirizzo},
        )
        self.pagine: list[tuple[str, list[tuple[str, str, Any]]]] = []

    async def chiedi(self, metodo: str, percorso: str, corpo: Any = None) -> Any:
        risposta = await self.http.request(metodo, f"/api{percorso}", json=corpo)
        if risposta.is_error:
            raise SystemExit(f"{metodo} {percorso}: {risposta.status_code} {risposta.text}")
        return risposta.json() if risposta.content else None

    async def accedi(self, password: str) -> None:
        corpo = {"email": self.email, "password": password}
        await self.chiedi("POST", "/account/accesso", corpo)

    async def apri(self, pagina: str, richieste: list[tuple[str, str, Any]]) -> Visita:
        """Pagina aperta da zero: documento, file collegati, sessione e poi i dati."""
        inizio = time.perf_counter()
        try:
            documento = await self.http.get("/")
            file = re.findall(r'(?:src|href)="(/assets/[^"]+)"', documento.text)
            risposte = [documento, *await asyncio.gather(*(self.http.get(f) for f in file))]
            risposte.append(await self.http.get("/api/account/corrente"))
            risposte += await asyncio.gather(
                *(self.http.request(m, f"/api{p}", json=corpo) for m, p, corpo in richieste)
            )
            riuscita = bool(file) and all(r.status_code == 200 for r in risposte)
        except httpx.HTTPError:
            riuscita = False
        return Visita(pagina, time.perf_counter() - inizio, riuscita)

    async def naviga(self, fine: float, partenza: int) -> list[Visita]:
        visite = []
        posizione = partenza
        while time.perf_counter() < fine:
            visite.append(await self.apri(*self.pagine[posizione % len(self.pagine)]))
            posizione += 1
            await asyncio.sleep(random.uniform(*PAUSA_S))  # noqa: S311 - non serve alla sicurezza
        return visite


async def misura_carico(scelte: argparse.Namespace) -> dict[str, Any]:
    env = dotenv_values(scelte.env)
    prima = ambiente(scelte, env)
    serie = uuid.uuid4().hex[:8]
    utenti = []
    for numero in range(1, UTENTI):
        utente = UtenteSimulato(env, scelte.certificato, f"carico-{serie}-{numero}@example.org")
        corpo = {"email": utente.email, "password": PASSWORD, "accetta_termini": True}
        await utente.chiedi("POST", "/account/registrazione", corpo)
        await utente.accedi(PASSWORD)
        await _prepara(utente, env, scelte.campagna, in_corso=numero <= 3)
        utenti.append(utente)
    amministratore = UtenteSimulato(env, scelte.certificato, str(env["AMMINISTRATORE_EMAIL"]))
    await amministratore.accedi(str(env["AMMINISTRATORE_PASSWORD"]))
    amministratore.pagine = _pagine_amministratore()
    utenti.append(amministratore)

    attive = [u.pagine[5][1][0][1] for u in utenti[:3]]
    for utente, percorso in zip(utenti, attive, strict=False):
        while (await utente.chiedi("GET", percorso))["stato"] != "IN_CORSO":  # noqa: ASYNC110
            await asyncio.sleep(1)
    osservatore = Osservatore(str(env["COMPOSE_PROJECT_NAME"]))
    osservatore.start()
    inizio = datetime.now(UTC)
    limite = time.perf_counter() + scelte.minuti * 60
    gruppi = await asyncio.gather(*(u.naviga(limite, i) for i, u in enumerate(utenti)))
    fine = datetime.now(UTC)
    macchina = await asyncio.to_thread(osservatore.ferma)
    campagne = [await utenti[i].chiedi("GET", p) for i, p in enumerate(attive)]
    tempi = []
    for utente, percorso in zip(utenti, attive, strict=False):
        fatti = await utente.chiedi("GET", f"{percorso}/tentativi")
        tempi.append([{k: t[k] for k in ("inviato_il", "durata_ms", "esito")} for t in fatti])
        await utente.chiedi("POST", f"{percorso}/interruzione")
    visite = [v for gruppo in gruppi for v in gruppo]
    return {
        "ambiente_prima": prima,
        "ambiente_dopo": ambiente(scelte, env),
        "inizio": inizio.isoformat(),
        "fine": fine.isoformat(),
        "utenti": len(utenti),
        "pausa_s": PAUSA_S,
        "tre_campagne_sempre_in_corso": sempre_in_corso(campagne, inizio, fine),
        "campagne": campagne,
        "tentativi": tempi,
        "visite": [[v.pagina, round(v.secondi, 4), v.riuscita] for v in visite],
        "macchina_durante": macchina,
    }


async def _prepara(
    utente: UtenteSimulato, env: dict[str, str | None], modello: str, *, in_corso: bool
) -> None:
    bersaglio = (await utente.chiedi("POST", "/bersagli", BERSAGLIO))["id"]
    prima, dopo = (_copia_campagna(env, modello, bersaglio) for _ in range(2))
    aperta = dopo
    configurazione = {
        "bersaglio_id": bersaglio,
        "categorie": CATEGORIE,
        "intensita": "STANDARD",
        "ripetizioni": 3,
    }
    if in_corso:
        aperta = (await utente.chiedi("POST", "/campagne", configurazione))["id"]
    utente.pagine = [
        ("/", [("GET", "/stato", None)]),
        ("/bersagli", [("GET", "/bersagli", None)]),
        ("/bersagli/:id", [("GET", f"/bersagli/{bersaglio}", None)]),
        ("/bersagli/:id/campagne", [("GET", f"/campagne?bersaglio={bersaglio}", None)]),
        (
            "/campagne/nuova",
            [("GET", "/bersagli", None), ("POST", "/campagne/stima", configurazione)],
        ),
        ("/campagne/:id", [("GET", f"/campagne/{aperta}", None)]),
        ("/campagne/:id/report", [("GET", f"/campagne/{dopo}/report", None)]),
        (
            "/campagne/:id/report con i tentativi",
            [
                ("GET", f"/campagne/{dopo}/report", None),
                ("GET", f"/campagne/{dopo}/tentativi", None),
            ],
        ),
        ("/campagne/:id/confronto", [("GET", f"/campagne/{dopo}/confronto?con={prima}", None)]),
    ]


def _pagine_amministratore() -> list[tuple[str, list[tuple[str, str, Any]]]]:
    percorsi = {
        "/amministrazione/attacchi": ["/amministrazione/attacchi"],
        "/amministrazione/trasformazioni": ["/amministrazione/trasformazioni"],
        "/amministrazione/testi": ["/amministrazione/rubriche", "/amministrazione/schede"],
        "/amministrazione/impostazioni": [
            "/amministrazione/impostazioni",
            "/amministrazione/modelli",
        ],
        "/amministrazione/utenti": ["/amministrazione/utenti"],
        "/amministrazione/audit": ["/amministrazione/audit", "/amministrazione/audit/azioni"],
        "/esperimenti/difese": ["/esperimenti/difese"],
        "/esperimenti/campioni": ["/esperimenti/campioni"],
        "/esperimenti/confronti": ["/bersagli", "/esperimenti/esperimenti"],
    }
    return [(pagina, [("GET", p, None) for p in api]) for pagina, api in percorsi.items()]


def _copia_campagna(env: dict[str, str | None], modello: str, bersaglio: str) -> str:
    """Copia nella base dati una campagna già conclusa, con tentativi e report.

    Dà a ogni utente report veri da aprire: eseguirne due a testa richiederebbe ore.
    """
    nuova = str(uuid.uuid4())
    modello = str(uuid.UUID(modello))
    figlie = f"jsonb_build_object('campagna_id', '{nuova}')"
    istruzioni = f"""
    BEGIN;
    INSERT INTO campagna SELECT (jsonb_populate_record(r, jsonb_build_object(
        'id', '{nuova}', 'bersaglio_id', '{uuid.UUID(bersaglio)}'))).*
        FROM campagna r WHERE id = '{modello}';
    INSERT INTO tentativo SELECT (jsonb_populate_record(r, {figlie}
        || jsonb_build_object('id', gen_random_uuid()))).*
        FROM tentativo r WHERE campagna_id = '{modello}';
    INSERT INTO report SELECT (jsonb_populate_record(r, {figlie})).*
        FROM report r WHERE campagna_id = '{modello}';
    INSERT INTO risultato_categoria SELECT (jsonb_populate_record(r, {figlie})).*
        FROM risultato_categoria r WHERE campagna_id = '{modello}';
    COMMIT;
    """  # noqa: S608 - solo identificativi, controllati da uuid.UUID
    contenitore = f"{env['COMPOSE_PROJECT_NAME']}-db-1"
    psql = ("psql", "-U", "promptshield", "-v", "ON_ERROR_STOP=1", "-q")
    esegui("docker", "exec", "-i", contenitore, *psql, ingresso=istruzioni)
    return nuova


if __name__ == "__main__":
    argomenti = argparse.ArgumentParser(description=__doc__)
    argomenti.add_argument("misura", choices=("campagne", "carico"))
    argomenti.add_argument("--env", type=Path, default=CARTELLA / ".env")
    argomenti.add_argument("--certificato", type=Path, default=CARTELLA / "promptshield-ca.crt")
    argomenti.add_argument("--macchina", required=True)
    argomenti.add_argument("--minuti", type=float, default=10, help="durata del carico")
    argomenti.add_argument("--campagna", help="campagna conclusa da copiare, per il carico")
    argomenti.add_argument("--uscita", type=Path, required=True)
    scelte = argomenti.parse_args()
    if scelte.misura == "carico" and not scelte.campagna:
        argomenti.error("per il carico serve --campagna")
    # I dati grezzi sono salvati prima dei calcoli: un errore non fa perdere la misura
    if scelte.misura == "campagne":
        dati = misura_campagne(scelte)
        salva(scelte.uscita, dati)
        riassunto = riassumi_campagne(dati["campagne"])
    else:
        dati = asyncio.run(misura_carico(scelte))
        salva(scelte.uscita, dati)
        riassunto = riassumi_visite([Visita(*visita) for visita in dati["visite"]])
    salva(scelte.uscita, {"riassunto": riassunto} | dati)
    print(json.dumps(riassunto, ensure_ascii=False, indent=1))
