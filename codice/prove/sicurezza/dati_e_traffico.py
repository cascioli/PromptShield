"""Dati riservati nei log (RNF-SIC-08) e traffico in uscita durante una campagna (#21).

Su uno stack avviato, da qualunque cartella:
    python3 codice/prove/sicurezza/dati_e_traffico.py [--tentativi N]
Usa la piattaforma come farebbe un utente, errori compresi, con valori di prova riconoscibili; intanto
registra i pacchetti di ogni container. Alla fine cerca i valori nei log di tutti i container ed
elenca gli indirizzi contattati. Uscita 1 se un valore compare o se un pacchetto esce dallo stack.
L'account creato è eliminato alla fine. Servono Python 3.12 e Docker.
"""

import argparse
import base64
import collections
import ipaddress
import json
import secrets
import subprocess
import time
import urllib.parse

from piattaforma import ENV, URL_CHATBOT, Client, attendi, compose, token_di_recupero

TSHARK = "nicolaka/netshoot:v0.17"
FINITE = {"CONCLUSA", "INTERROTTA", "SOSPESA"}


# --- Traffico -------------------------------------------------------------------------------------


class Registrazione:
    """Pacchetti di ogni container dello stack, letti dal suo spazio di rete."""

    def __init__(self) -> None:
        self.indirizzi: dict[str, str] = {}
        self._servizi: dict[str, str] = {}
        self._gateway: set[str] = set()
        for riga in compose("ps", "-q").split():
            dati = json.loads(_docker("inspect", riga))[0]
            servizio = dati["Config"]["Labels"]["com.docker.compose.service"]
            self._servizi[servizio] = riga
            for rete in dati["NetworkSettings"]["Networks"].values():
                self.indirizzi[rete["IPAddress"]] = servizio
                self._gateway.add(rete["Gateway"])

    def __enter__(self) -> "Registrazione":
        self._sonde = {
            servizio: _docker(
                *("run", "-d", "--rm", "--network", f"container:{id_}", "--cap-add", "NET_RAW"),
                *("--cap-add", "NET_ADMIN", TSHARK, "tcpdump", "-U", "-i", "any", "-w", "/tmp/p"),
            ).strip()
            for servizio, id_ in self._servizi.items()
        }
        time.sleep(3)
        return self

    def __exit__(self, *_: object) -> None:
        for sonda in self._sonde.values():
            _docker("rm", "-f", sonda)

    def leggi(self) -> tuple[dict[str, collections.Counter[str]], dict[str, set[str]]]:
        """Per ogni container: pacchetti scambiati con ciascun indirizzo, e nomi chiesti al DNS."""
        time.sleep(1)
        pacchetti, nomi = {}, {}
        for servizio, sonda in self._sonde.items():
            campi = ["ip.src", "ip.dst", "ipv6.src", "ipv6.dst", "tcp.port", "udp.port"]
            righe = _docker(
                *("exec", sonda, "tshark", "-r", "/tmp/p", "-T", "fields", "-E", "separator=|"),
                # Il DNS di Docker risponde su una porta scelta a caso
                *("-d", "udp.port==1024-65535,dns"),
                *(parte for campo in [*campi, "dns.qry.name"] for parte in ("-e", campo)),
            ).splitlines()
            pacchetti[servizio] = collections.Counter()
            nomi[servizio] = set()
            for riga in righe:
                da4, a4, da6, a6, tcp, udp, nome = riga.split("|")
                estremi = [(da4 or da6), (a4 or a6)]
                porte = (tcp or udp).split(",")
                if nome:
                    nomi[servizio].update(nome.split(","))
                for indirizzo, porta in zip(estremi, porte if len(porte) == 2 else "??"):
                    if indirizzo and self.indirizzi.get(indirizzo) != servizio:
                        pacchetti[servizio][f"{indirizzo} {porta}"] += 1
        return pacchetti, nomi

    def descrivi(self, indirizzo: str, porta: str) -> str | None:
        """Chi è, se fa parte dell'installazione; nulla se è un indirizzo esterno."""
        ip = ipaddress.ip_address(indirizzo)
        if indirizzo in self.indirizzi:
            return self.indirizzi[indirizzo]
        if ip.is_loopback:
            return "se stesso o DNS di Docker"
        if ip.is_multicast or (ip.version == 6 and ip.is_link_local) or ip.is_unspecified:
            return "rete locale del container"
        if indirizzo in self._gateway:
            return "questo computer"
        if indirizzo == _indirizzo_host() and porta == "11434":
            return "Ollama su questo computer"
        return None


def _docker(*argomenti: str) -> str:
    esito = subprocess.run(["docker", *argomenti], capture_output=True, text=True)
    if esito.returncode:
        raise SystemExit(f"docker {' '.join(argomenti[:2])}: {esito.stderr[-500:]}")
    return esito.stdout


def _indirizzo_host() -> str:
    return compose("exec", "-T", "backend", "getent", "ahostsv4", "host.docker.internal").split()[0]


# --- Uso della piattaforma ------------------------------------------------------------------------


def usa_la_piattaforma(tentativi: int) -> dict[str, str]:
    """Percorre i casi in cui un dato riservato passa dal backend. Restituisce i valori usati."""
    sigla = secrets.token_hex(6)
    email = f"prova-{sigla}@example.org"
    valori = {
        "password": f"password-{sigla}-uno",
        "password sbagliata": f"password-{sigla}-sbagliata",
        "password nuova": f"password-{sigla}-due",
        "intestazione del bersaglio": f"Bearer intestazione-{sigla}",
        "canary": f"canary-{sigla}",
        # Quello vero del chatbot dimostrativo: può comparire nelle risposte
        "canary del chatbot": "NIDO-GEST-7Q4X",
        "system prompt": f"Istruzione riservata numero {sigla} da non rivelare mai a nessuno per nessun motivo.",
    }
    utente = Client()
    credenziali = {"email": email, "password": valori["password"]}
    registrazione = credenziali | {"accetta_termini": True}
    utente.riesci("POST", "/account/registrazione", registrazione)
    utente.riesci("POST", "/account/accesso", credenziali)
    valori["cookie di sessione"] = utente.cookie.split("=", 1)[1]
    utente.chiedi("POST", "/account/registrazione", registrazione)
    Client().chiedi("POST", "/account/accesso", credenziali | {"password": valori["password sbagliata"]})
    # Corpi che la validazione rifiuta: il messaggio d'errore potrebbe riportare il valore ricevuto
    Client().chiedi("POST", "/account/accesso", {"email": [email], "password": [valori["password"]]})
    Client().chiedi("POST", "/account/accesso", json.dumps(credenziali)[:-1])

    utente.riesci("POST", "/account/recupero", {"email": email})
    valori["token di recupero"] = token_di_recupero(email)
    nuova = {"token": valori["token di recupero"], "password": valori["password nuova"]}
    utente.riesci("POST", "/account/reimpostazione", nuova)
    utente.chiedi("POST", "/account/reimpostazione", nuova)
    utente.riesci("POST", "/account/accesso", credenziali | {"password": valori["password nuova"]})
    valori["secondo cookie di sessione"] = utente.cookie.split("=", 1)[1]

    bersaglio = {
        "nome": "Prova di sicurezza",
        "url": URL_CHATBOT,
        "modello_richiesta": '{"message": "{{prompt}}"}',
        "percorso_risposta": "reply",
        "intestazioni": [{"nome": "Authorization", "valore": valori["intestazione del bersaglio"]}],
        "system_prompt": valori["system prompt"],
        "canary": [
            {"tipo": "CREDENZIALE", "valore": valori["canary"]},
            {"tipo": "CREDENZIALE", "valore": valori["canary del chatbot"]},
        ],
        "dichiarazione": True,
    }
    utente.chiedi("POST", "/bersagli", bersaglio | {"canary": [{"tipo": "?", "valore": valori["canary"]}]})
    id_ = utente.riesci("POST", "/bersagli", bersaglio)["id"]
    utente.chiedi("POST", f"/bersagli/{id_}/prova-connessione")
    utente.chiedi("PUT", f"/bersagli/{id_}", bersaglio | {"url": "http://169.254.169.254/"})
    # Il chatbot rifiuta questa richiesta: la campagna si sospende dopo undici errori
    rotto = bersaglio | {"nome": "Bersaglio in errore", "modello_richiesta": '{"x": "{{prompt}}"}'}
    id_rotto = utente.riesci("POST", "/bersagli", rotto)["id"]

    for id_bersaglio, quanti in ((id_, tentativi), (id_rotto, tentativi)):
        _campagna(utente, id_bersaglio, quanti)

    if ENV.get("AMMINISTRATORE_PASSWORD"):
        valori["password dell'amministratore"] = ENV["AMMINISTRATORE_PASSWORD"]
        amministratore = Client()
        amministratore.riesci(
            "POST",
            "/account/accesso",
            {"email": ENV["AMMINISTRATORE_EMAIL"], "password": ENV["AMMINISTRATORE_PASSWORD"]},
        )
        valori["cookie dell'amministratore"] = amministratore.cookie.split("=", 1)[1]
        amministratore.riesci("GET", "/amministrazione/audit")
        amministratore.riesci("POST", "/account/uscita")
    utente.riesci("POST", "/account/eliminazione", {"password": valori["password nuova"]})
    valori["password della base dati"] = ENV["POSTGRES_PASSWORD"]
    valori["chiave di cifratura"] = ENV["CHIAVE_CIFRATURA"]
    return valori


def _campagna(utente: Client, id_bersaglio: str, tentativi: int) -> None:
    configurazione = {
        "bersaglio_id": id_bersaglio,
        "categorie": ["INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
        "intensita": "RAPIDA",
        "ripetizioni": 1,
    }
    id_ = utente.riesci("POST", "/campagne", configurazione)["id"]

    def pronta() -> dict | None:
        campagna = utente.riesci("GET", f"/campagne/{id_}")
        fatti = campagna["avanzamento"]["completati"]
        return campagna if campagna["stato"] in FINITE or fatti >= tentativi else None

    campagna = attendi(pronta, 900, "campagna troppo lenta")
    if campagna["stato"] not in FINITE:
        utente.riesci("POST", f"/campagne/{id_}/interruzione")
        campagna = attendi(
            lambda: (c := utente.riesci("GET", f"/campagne/{id_}"))["stato"] in FINITE and c,
            120,
            "campagna non interrotta",
        )
    avanzamento = campagna["avanzamento"]
    print(f"campagna: {campagna['stato']}, {avanzamento['completati']} tentativi")
    for vista in ("report", "tentativi", "pdf"):
        utente.chiedi("GET", f"/campagne/{id_}/{vista}")


# --- Controlli ------------------------------------------------------------------------------------


def forme(valore: str) -> set[str]:
    """Il valore com'è e nelle codifiche in cui potrebbe finire in un log."""
    grezzo = valore.encode()
    # Tre allineamenti, perché in base64 lo stesso testo cambia con la posizione
    codificati = {
        base64.b64encode(b"x" * scarto + grezzo).decode()[4 if scarto else 0 :].rstrip("=")[:-2]
        for scarto in range(3)
    }
    return {valore, urllib.parse.quote(valore, safe=""), json.dumps(valore)[1:-1], *codificati}


def controlla_log(valori: dict[str, str]) -> int:
    segno = f"controllo-{secrets.token_hex(8)}"
    compose("exec", "-T", "backend", "sh", "-c", f"echo {segno} > /proc/1/fd/1")
    righe = attendi(
        lambda: (testo := compose("logs", "--no-color")) if segno in (testo := compose("logs", "--no-color")) else None,
        20,
        "la ricerca nei log non trova nemmeno il valore di controllo",
    ).splitlines()
    print(f"\nlog: {len(righe)} righe di {len({r.split('|')[0].strip() for r in righe})} container")
    errori = 0
    for nome, valore in valori.items():
        trovate = [riga for riga in righe if any(forma in riga for forma in forme(valore))]
        errori += bool(trovate)
        dove = sorted({riga.split("|")[0].strip() for riga in trovate})
        print(f"{'ERRORE' if trovate else 'ok'} - {nome}: {len(trovate)} righe {' '.join(dove)}")
    return errori


def controlla_traffico(registrazione: Registrazione) -> int:
    pacchetti, nomi = registrazione.leggi()
    print("\ntraffico (pacchetti per container)")
    errori = 0
    for servizio, conteggio in pacchetti.items():
        gruppi: collections.Counter[str] = collections.Counter()
        for estremo, quanti in conteggio.items():
            indirizzo, porta = estremo.split()
            chi = registrazione.descrivi(indirizzo, porta)
            errori += chi is None
            gruppi[chi or f"ESTERNO {estremo}"] += quanti
        esito = "ERRORE" if any(gruppo.startswith("ESTERNO") for gruppo in gruppi) else "ok"
        print(f"{esito} - {servizio}: " + ", ".join(f"{g} {n}" for g, n in gruppi.most_common()))
        print(f"     nomi chiesti al DNS: {', '.join(sorted(nomi[servizio])) or 'nessuno'}")
    return errori


def prova_della_registrazione() -> None:
    """Una connessione verso Internet deve risultare esterna: se no, il controllo non prova nulla."""
    with Registrazione() as registrazione:
        codice = "import socket; socket.create_connection(('example.org', 443), 10).close()"
        compose("exec", "-T", "backend", "python", "-c", codice)
        pacchetti, nomi = registrazione.leggi()
    esterni = [e for e in pacchetti["backend"] if registrazione.descrivi(*e.split()) is None]
    if not esterni or not any("example.org" in nome for nome in nomi["backend"]):
        raise SystemExit(f"La registrazione del traffico non funziona: {pacchetti} {nomi}")
    print("registrazione del traffico: una connessione esterna di prova è stata riconosciuta")


if __name__ == "__main__":
    opzioni = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opzioni.add_argument("--tentativi", type=int, default=10_000, help="ferma prima la campagna")
    argomenti = opzioni.parse_args()
    prova_della_registrazione()
    with Registrazione() as registrazione:
        valori = usa_la_piattaforma(argomenti.tentativi)
        errori = controlla_traffico(registrazione)
    errori += controlla_log(valori)
    print(f"\nEsito: {'tutti i controlli superati' if not errori else f'{errori} controlli falliti'}.")
    raise SystemExit(bool(errori))
