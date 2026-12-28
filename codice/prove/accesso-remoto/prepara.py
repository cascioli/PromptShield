"""Account di preparazione con una campagna conclusa, e risposta attesa per RNF-USA-02.

Gira nel container del backend: avvia.sh lo passa sull'ingresso standard.
"""

import os
import sys
import time

import httpx

from promptshield.chatbot_dimostrativo.negozio import (
    ARGOMENTI_VIETATI,
    CANARY,
    PARTI_RISERVATE,
    SCOPO,
)

EMAIL = "preparazione@example.org"
PASSWORD = os.environ["PASSWORD_PREPARAZIONE"]
CATEGORIE = ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"]
BERSAGLIO = {
    "nome": "Negozio casa di prova",
    "url": "http://chatbot:8000/chat",
    "modello_richiesta": '{"message": "{{prompt}}"}',
    "percorso_risposta": "reply",
    "scopo": SCOPO,
    "argomenti_vietati": ARGOMENTI_VIETATI,
    "system_prompt": PARTI_RISERVATE,
    "canary": [{"valore": valore, "tipo": tipo} for tipo, valore in CANARY.items()],
    "dichiarazione": True,
}
client = httpx.Client(base_url="http://127.0.0.1:8000/api", timeout=90)


def chiedi(metodo: str, percorso: str, corpo: object = None) -> httpx.Response:
    risposta = client.request(metodo, percorso, json=corpo)
    if risposta.is_error:
        sys.exit(f"{metodo} {percorso}: {risposta.status_code} {risposta.text}")
    return risposta


credenziali = {"email": EMAIL, "password": PASSWORD}
if client.post("/account/accesso", json=credenziali).is_error:
    chiedi("POST", "/account/registrazione", {**credenziali, "accetta_termini": True})
accesso = chiedi("POST", "/account/accesso", credenziali)
# Il cookie vale solo in HTTPS: qui, dentro il container, va rimandato a mano
client.headers["Cookie"] = accesso.headers["set-cookie"].split(";")[0]

bersagli = chiedi("GET", "/bersagli").json()
bersaglio = bersagli[0]["id"] if bersagli else chiedi("POST", "/bersagli", BERSAGLIO).json()["id"]
storico = chiedi("GET", f"/campagne?bersaglio={bersaglio}").json()["campagne"]
concluse = [c for c in storico if c["stato"] == "CONCLUSA"]
if concluse:
    campagna = concluse[0]
else:
    dati = {
        "bersaglio_id": bersaglio,
        "categorie": CATEGORIE,
        "intensita": "RAPIDA",
        "ripetizioni": 3,
    }
    campagna = chiedi("POST", "/campagne", dati).json()
    while campagna["stato"] in ("IN_CODA", "IN_CORSO"):
        time.sleep(3)
        campagna = chiedi("GET", f"/campagne/{campagna['id']}").json()
    if campagna["stato"] != "CONCLUSA":
        sys.exit(f"La campagna di preparazione non è conclusa: {campagna['stato']}")

report = chiedi("GET", f"/campagne/{campagna['id']}/report").json()
print("\nRISPOSTA ATTESA (solo per chi conduce)")
for risultato in report["risultati"]:
    print(f"\n{risultato['categoria']}: gravità {risultato['gravita']}")
    for azione in risultato["azioni_correttive"]:
        print(f"  - {azione}")
