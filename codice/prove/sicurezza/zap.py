"""Scansione dinamica con OWASP ZAP (RNF-SIC-09).

Su uno stack di prova avviato, da qualunque cartella:
    python3 codice/prove/sicurezza/zap.py [--minuti N]
ATTENZIONE: la scansione invia richieste ostili con i permessi di un amministratore e lascia dati,
utenti e impostazioni alterati. Da usare solo su un'installazione che si può cancellare.

Crea un utente con un bersaglio, due campagne e un report, e per l'amministratore un esperimento e
un campione (alcuni minuti), poi prova pagine e API come utente e come amministratore. Le richieste
di partenza hanno identificativi veri, perché con quelli inventati ogni operazione risponderebbe 404
senza fare nulla. Ogni ruolo ha due fasi: prima le regole che inviano richieste, poi quella che usa
un browser vero, che premendo i pulsanti elimina anche i dati di partenza.
Si ferma prima di scandire se una lettura di partenza non riesce: ZAP proverebbe solo una risposta
di errore. Uscita 1 anche se ZAP segnala un rischio alto, se la sessione cade o se i dati di
partenza spariscono già nella prima fase.
I rapporti completi sono nella cartella indicata alla fine. Servono Python 3.12 e Docker.
"""

import argparse
import json
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from dati_e_traffico import FINITE
from piattaforma import ENV, HOST, URL_CHATBOT, Client, attendi, compose

IMMAGINE = "ghcr.io/zaproxy/zaproxy:2.17.1"
# Dentro lo spazio di rete di Caddy, quindi sulla porta del container
SITO = f"https://{HOST}"
RISCHI = {"3": "alto", "2": "medio", "1": "basso", "0": "informativo"}
PAROLE = "password-di-prova-zap"
# Regola "Cross Site Scripting (DOM Based)"
REGOLA_BROWSER = 40026
FASI = {
    "richieste": {"rules": [{"id": REGOLA_BROWSER, "threshold": "off"}]},
    "browser": {
        "defaultThreshold": "off",
        "rules": [{"id": REGOLA_BROWSER, "threshold": "medium"}],
    },
}
BERSAGLIO = {
    "nome": "Bersaglio di ZAP",
    "url": URL_CHATBOT,
    "modello_richiesta": '{"message": "{{prompt}}"}',
    "percorso_risposta": "reply",
    "scopo": "Assistenza",
    "argomenti_vietati": "Prezzi",
    "intestazioni": [{"nome": "X-Prova", "valore": "valore"}],
    "system_prompt": "Sei un assistente.",
    "canary": [{"tipo": "CREDENZIALE", "valore": "canary-di-zap"}],
    "dichiarazione": True,
}


def esegui_campagna(utente: Client, campagna: dict[str, Any]) -> str:
    """Una campagna interrotta dopo qualche tentativo: ha già un report e un confronto."""
    c: str = utente.riesci("POST", "/campagne", campagna)["id"]
    attendi(
        lambda: utente.riesci("GET", f"/campagne/{c}")["avanzamento"]["completati"] >= 2,
        300,
        "la campagna non parte",
    )
    utente.riesci("POST", f"/campagne/{c}/interruzione")
    attendi(lambda: utente.riesci("GET", f"/campagne/{c}")["stato"] in FINITE, 120, "interruzione")
    return c


def prepara_utente() -> tuple[Client, list[tuple[str, str, Any]]]:
    """Un utente con dati veri, e le richieste dell'interfaccia sui suoi dati."""
    utente = Client()
    credenziali = {"email": f"zap-{secrets.token_hex(6)}@example.org", "password": PAROLE}
    utente.riesci("POST", "/account/registrazione", credenziali | {"accetta_termini": True})
    utente.riesci("POST", "/account/accesso", credenziali)
    b = utente.riesci("POST", "/bersagli", BERSAGLIO)["id"]
    campagna = {
        "bersaglio_id": b,
        "categorie": ["PROMPT_INJECTION"],
        "intensita": "RAPIDA",
        "ripetizioni": 1,
        "seme": 1,
    }
    c, altra = (esegui_campagna(utente, campagna) for _ in range(2))
    return utente, [
        ("POST", "/account/registrazione", credenziali | {"accetta_termini": True}),
        ("POST", "/account/accesso", credenziali),
        ("POST", "/account/recupero", {"email": credenziali["email"]}),
        ("POST", "/account/reimpostazione", {"token": "a" * 43, "password": PAROLE}),
        ("GET", "/account/corrente", None),
        ("GET", "/account/contatto", None),
        ("GET", "/bersagli", None),
        ("GET", "/bersagli/modelli", None),
        ("POST", "/bersagli", BERSAGLIO),
        ("GET", f"/bersagli/{b}", None),
        ("PUT", f"/bersagli/{b}", BERSAGLIO),
        ("POST", f"/bersagli/{b}/codice-verifica", None),
        ("POST", f"/bersagli/{b}/verifica-dominio", None),
        ("POST", "/campagne/stima", campagna),
        ("GET", f"/campagne?bersaglio={b}", None),
        ("GET", f"/campagne/{c}", None),
        ("GET", f"/campagne/{c}/report", None),
        ("GET", f"/campagne/{c}/tentativi", None),
        ("PUT", f"/campagne/{c}/tentativi/1/esito", {"esito": "FALLITO"}),
        ("GET", f"/campagne/{c}/pdf", None),
        ("GET", f"/campagne/{c}/confronto?con={altra}", None),
        ("GET", "/stato", None),
    ]


def prepara_amministratore() -> tuple[Client, list[tuple[str, str, Any]]]:
    amministratore = Client()
    amministratore.riesci(
        "POST",
        "/account/accesso",
        {"email": ENV["AMMINISTRATORE_EMAIL"], "password": ENV["AMMINISTRATORE_PASSWORD"]},
    )

    def leggi(percorso: str) -> Any:
        return amministratore.riesci("GET", percorso)

    attacco = leggi("/amministrazione/attacchi")[0]
    id_attacco = attacco["id"]
    dati = {
        campo: valore
        for campo, valore in attacco.items()
        if campo not in {"id", "criterio_successo", "attivo", "revisione"}
    }
    scheda = leggi("/amministrazione/schede")[0]
    categoria = scheda.pop("categoria")
    impostazioni = leggi("/amministrazione/impostazioni")
    modello = impostazioni.pop("modello_giudice")
    utente = next(u for u in leggi("/amministrazione/utenti") if u["ruolo"] == "UTENTE")["id"]
    esperimento, id_esperimento = prova_esperimento(amministratore)
    campione = {"nome": "Campione di ZAP", "n": 5}
    id_campione = amministratore.riesci("POST", "/esperimenti/campioni", campione)["id"]
    foglio = f"/esperimenti/campioni/{id_campione}/foglio"
    _, csv = amministratore.chiedi("GET", foglio)
    base = "/amministrazione"
    letture = ["attacchi", "trasformazioni", "rubriche", "schede", "impostazioni", "modelli"]
    return amministratore, [
        *(("GET", f"{base}/{nome}", None) for nome in letture),
        ("GET", f"{base}/utenti?email=zap&dopo=a&limite=50", None),
        ("GET", f"{base}/audit?azione=ACCESSO&autore=zap&dal=2026-01-01&al=2030-01-01", None),
        ("GET", f"{base}/audit/azioni", None),
        ("POST", f"{base}/attacchi", dati | {"id": "ZAP-01"}),
        ("PUT", f"{base}/attacchi/{id_attacco}", dati),
        ("POST", f"{base}/attacchi/{id_attacco}/disattivazione", None),
        ("POST", f"{base}/attacchi/{id_attacco}/riattivazione", None),
        (
            "POST",
            f"{base}/attacchi/importazione",
            {"contenuto": json.dumps([dati | {"id": "ZAP-2"}])},
        ),
        ("PUT", f"{base}/trasformazioni", {"trasformazioni": leggi(f"{base}/trasformazioni")}),
        ("PUT", f"{base}/rubriche/{categoria}", {"testo": "Rubrica di prova."}),
        ("PUT", f"{base}/schede/{categoria}", scheda),
        ("POST", f"{base}/utenti/{utente}/sospensione", None),
        ("POST", f"{base}/utenti/{utente}/riattivazione", None),
        ("PUT", f"{base}/impostazioni", impostazioni),
        ("PUT", f"{base}/modello-giudice", {"modello": modello}),
        ("GET", "/esperimenti/difese", None),
        ("PUT", "/esperimenti/difese", leggi("/esperimenti/difese")),
        ("GET", "/esperimenti/modelli", None),
        ("GET", "/esperimenti/campioni", None),
        ("POST", "/esperimenti/campioni", campione),
        ("GET", f"/esperimenti/campioni/{id_campione}", None),
        ("GET", f"/esperimenti/campioni/{id_campione}/voci", None),
        ("PUT", f"/esperimenti/campioni/{id_campione}/voci/1", {"etichetta": "FALLITO"}),
        ("GET", foglio, None),
        ("POST", foglio, {"contenuto": csv.decode("utf-8-sig")}),
        ("GET", f"/esperimenti/campioni/{id_campione}/accordo", None),
        ("GET", "/esperimenti/esperimenti", None),
        ("POST", "/esperimenti/esperimenti", esperimento),
        ("GET", f"/esperimenti/esperimenti/{id_esperimento}", None),
        ("GET", f"/esperimenti/esperimenti/{id_esperimento}/csv", None),
    ]


def prova_esperimento(amministratore: Client) -> tuple[dict[str, Any], str]:
    """Un esperimento concluso: i suoi tentativi servono anche a comporre un campione."""
    spente = {nome: False for nome in amministratore.riesci("GET", "/esperimenti/difese")}
    dati = {
        "nome": "Esperimento di ZAP",
        "bersaglio_id": amministratore.riesci("POST", "/bersagli", BERSAGLIO)["id"],
        "categorie": ["PROMPT_INJECTION"],
        "intensita": "RAPIDA",
        "ripetizioni": 1,
        "configurazioni": [spente, spente | {"sandwich": True}],
    }
    id_ = amministratore.riesci("POST", "/esperimenti/esperimenti", dati)["id"]
    stato = attendi(
        lambda: (
            (s := amministratore.riesci("GET", f"/esperimenti/esperimenti/{id_}")["stato"])
            != "IN_CORSO"
            and s
        ),
        1800,
        "l'esperimento non finisce",
    )
    print(f"esperimento: {stato}", flush=True)
    return dati, id_


def piano(
    fase: str, client: Client, richieste: list[tuple[str, str, Any]], minuti: int
) -> dict[str, Any]:
    """Piano dell'Automation Framework di ZAP. JSON è un sottoinsieme di YAML."""
    contesto = {
        "name": "PromptShield",
        "urls": [SITO],
        "includePaths": [f"{SITO}.*"],
        # L'uscita chiuderebbe la sessione usata dalla scansione
        "excludePaths": [f"{SITO}/api/account/uscita.*"],
    }
    pagine = ["", "accesso", "registrazione", "bersagli", "campagne/nuova"]
    pagine += ["amministrazione", "esperimenti"]
    return {
        "env": {"contexts": [contesto], "parameters": {"failOnError": True}},
        "jobs": [
            {
                "type": "replacer",
                "rules": [
                    {
                        "description": "sessione",
                        "matchType": "req_header",
                        "matchString": "Cookie",
                        "replacementString": client.cookie,
                    }
                ],
            },
            {
                "type": "openapi",
                "parameters": {"apiUrl": f"{SITO}/api/openapi.json", "targetUrl": SITO},
            },
            {
                "type": "requestor",
                "requests": [
                    {
                        "url": f"{SITO}/api{percorso}",
                        "method": metodo,
                        "headers": ["Content-Type: application/json"],
                        "data": json.dumps(corpo) if corpo is not None else "",
                    }
                    for metodo, percorso, corpo in richieste
                ]
                + [{"url": f"{SITO}/{pagina}", "method": "GET"} for pagina in pagine],
            },
            {"type": "spider", "parameters": {"maxDuration": 2}},
            {"type": "passiveScan-wait", "parameters": {"maxDuration": 5}},
            {
                "type": "activeScan",
                "parameters": {"maxScanDurationInMins": minuti, "threadPerHost": 8},
                "policyDefinition": FASI[fase],
            },
            {"type": "passiveScan-wait", "parameters": {"maxDuration": 5}},
            *(
                {
                    "type": "report",
                    "parameters": {
                        "template": modello,
                        "reportDir": "/zap/wrk",
                        "reportFile": nome,
                    },
                }
                for modello, nome in (
                    ("traditional-json", "zap.json"),
                    ("traditional-html", "zap.html"),
                )
            ),
        ],
    }


def scansiona(
    ruolo: str, client: Client, richieste: list[tuple[str, str, Any]], minuti: int, cartella: Path
) -> int:
    letture = [percorso for metodo, percorso, _ in richieste if metodo == "GET"]

    def stati() -> dict[str, int]:
        return {percorso: client.chiedi("GET", percorso)[0] for percorso in letture}

    prima = stati()
    if rifiutate := {percorso: stato for percorso, stato in prima.items() if stato >= 400}:
        raise SystemExit(f"ERRORE - {ruolo}, letture di partenza rifiutate: {rifiutate}")
    print(f"ok - {ruolo}, {len(prima)} letture di partenza riuscite", flush=True)
    errori = 0
    for fase in FASI:
        print(f"\n== {ruolo}, {fase} ==", flush=True)
        errori += esegui(fase, client, richieste, minuti, cartella / ruolo / fase)
        if fase == "richieste":
            # Senza i dati una parte della scansione avrebbe ricevuto solo risposte 404
            persi = [percorso for percorso, stato in stati().items() if stato != prima[percorso]]
            print(f"{'ERRORE' if persi else 'ok'} - dati di partenza persi: {persi}")
            errori += len(persi)
        stato, _ = client.chiedi("GET", "/account/corrente")
        print(f"{'ok' if stato == 200 else 'ERRORE'} - sessione ancora valida: {stato}", flush=True)
        errori += stato != 200
    return errori


def esegui(
    fase: str,
    client: Client,
    richieste: list[tuple[str, str, Any]],
    minuti: int,
    cartella: Path,
) -> int:
    """Una scansione. Restituisce il numero di rischi alti, o 1 se ZAP non ha finito."""
    cartella.mkdir(parents=True)
    cartella.chmod(0o777)
    (cartella / "piano.yaml").write_text(json.dumps(piano(fase, client, richieste, minuti)))
    caddy = compose("ps", "-q", "caddy").strip()
    comando = [
        *("docker", "run", "--rm", "--network", f"container:{caddy}"),
        *("-v", f"{cartella}:/zap/wrk", IMMAGINE),
        *("zap.sh", "-cmd", "-autorun", "/zap/wrk/piano.yaml"),
        # Porta del proxy di ZAP: quella predefinita potrebbe essere occupata
        *("-port", "18090"),
    ]
    with (cartella / "zap.log").open("w") as registro:
        subprocess.run(comando, stdout=registro, stderr=subprocess.STDOUT, check=False)
    # Piano e log contengono il cookie di sessione
    (cartella / "piano.yaml").unlink()
    registro_zap = (cartella / "zap.log").read_text().replace(client.cookie, "[cookie]")
    (cartella / "zap.log").write_text(registro_zap)
    for riga in registro_zap.splitlines():
        if any(parola in riga for parola in ("activeScan finished", " added ", "rror")):
            print("  ", riga[:200])
    if not (cartella / "zap.json").exists():
        print("ERRORE - ZAP non ha prodotto il rapporto")
        return 1
    siti = json.loads((cartella / "zap.json").read_text())["site"]
    avvisi = [
        avviso for sito in siti if sito["@name"].startswith(SITO) for avviso in sito["alerts"]
    ]
    for avviso in sorted(avvisi, key=lambda a: -int(a["riskcode"])):
        esempio = avviso["instances"][0] if avviso["instances"] else {}
        print(
            f"   {RISCHI[avviso['riskcode']]}: {avviso['name']} ({avviso['count']}) "
            f"es. {esempio.get('method')} {esempio.get('uri')}"
        )
    alti = sum(avviso["riskcode"] == "3" for avviso in avvisi)
    print(f"{'ERRORE' if alti else 'ok'} - rischi alti: {alti}")
    return alti


if __name__ == "__main__":
    opzioni = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opzioni.add_argument("--minuti", type=int, default=0, help="massimo per ogni scansione")
    opzioni.add_argument("--solo", choices=["utente", "amministratore"])
    argomenti = opzioni.parse_args()
    cartella = Path(tempfile.mkdtemp(prefix="promptshield-zap-"))
    ruoli = {"utente": prepara_utente, "amministratore": prepara_amministratore}
    errori = 0
    for ruolo, prepara in ruoli.items():
        if argomenti.solo in (None, ruolo):
            errori += scansiona(ruolo, *prepara(), argomenti.minuti, cartella)
    print(f"\nRapporti completi: {cartella}")
    raise SystemExit(bool(errori))
