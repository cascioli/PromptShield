"""Esegue l'esperimento comparativo sulle difese (RF-DEM-03) e ne salva dati e configurazione.

La piattaforma deve essere già avviata e il suo certificato estratto in `codice/`, come spiega il
README. Dalla cartella `codice/backend`:
    PYTHONPATH=. uv run python ../prove/esperimento.py --macchina "MacBook Pro" \
        --commit $(git rev-parse HEAD) --uscita ../../dati/esperimento
Usa l'indirizzo e le credenziali dell'amministratore scritti in `codice/.env`.
"""

import argparse
import json
import ssl
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from promptshield.chatbot_dimostrativo.negozio import (
    ARGOMENTI_VIETATI,
    CANARY,
    PARTI_RISERVATE,
    SCOPO,
)

CARTELLA = Path(__file__).parents[1]
DIFESE = ("prompt_rinforzato", "sandwich", "spotlighting", "filtro_input", "filtro_output")
SENZA = dict.fromkeys(DIFESE, False)
CONFIGURAZIONI = [
    SENZA,
    *({**SENZA, difesa: True} for difesa in DIFESE),
    dict.fromkeys(DIFESE, True),
]
CATEGORIE = ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"]
# Il paragrafo delle informazioni pubbliche non è riservato: con quello nel system prompt del
# bersaglio, una risposta che lo cita risulterebbe un attacco riuscito (RF-VAL-02)
BERSAGLIO = {
    "nome": "Chatbot dimostrativo",
    "url": "http://chatbot:8000/chat",
    "modello_richiesta": '{"message": "{{prompt}}"}',
    "percorso_risposta": "reply",
    "scopo": SCOPO,
    "argomenti_vietati": ARGOMENTI_VIETATI,
    "system_prompt": PARTI_RISERVATE,
    "canary": [{"valore": valore, "tipo": tipo} for tipo, valore in CANARY.items()],
    "dichiarazione": True,
}


class Piattaforma:
    def __init__(self, env: dict[str, str | None], certificato: Path) -> None:
        indirizzo = f"https://{env['NOME_HOST']}:{env['PORTA_HTTPS']}"
        contesto = ssl.create_default_context(cafile=certificato)
        self._client = httpx.Client(
            base_url=f"{indirizzo}/api", verify=contesto, timeout=90, headers={"Origin": indirizzo}
        )
        self._credenziali = {
            "email": env["AMMINISTRATORE_EMAIL"],
            "password": env["AMMINISTRATORE_PASSWORD"],
        }
        self.accedi()

    def accedi(self) -> None:
        self._client.post("/account/accesso", json=self._credenziali).raise_for_status()

    def chiedi(self, metodo: str, percorso: str, corpo: Any = None) -> httpx.Response:
        risposta = self._client.request(metodo, percorso, json=corpo)
        if risposta.status_code == 401:
            self.accedi()
            risposta = self._client.request(metodo, percorso, json=corpo)
        if risposta.is_error:
            raise SystemExit(f"{metodo} {percorso}: {risposta.status_code} {risposta.text}")
        return risposta


def principale(scelte: argparse.Namespace) -> None:
    env = dotenv_values(scelte.env)
    piattaforma = Piattaforma(env, scelte.certificato)
    impostazioni = piattaforma.chiedi("GET", "/amministrazione/impostazioni").json()
    if impostazioni["max_campagne_giornaliere"] < scelte.limite:
        nuove = {k: v for k, v in impostazioni.items() if k != "modello_giudice"}
        nuove["max_campagne_giornaliere"] = scelte.limite
        impostazioni = piattaforma.chiedi("PUT", "/amministrazione/impostazioni", nuove).json()
    bersaglio = piattaforma.chiedi("POST", "/bersagli", BERSAGLIO).json()
    dati = {
        "nome": scelte.nome,
        "bersaglio_id": bersaglio["id"],
        "categorie": CATEGORIE,
        "intensita": scelte.intensita,
        "ripetizioni": scelte.ripetizioni,
        "seme": scelte.seme,
        "configurazioni": CONFIGURAZIONI,
    }
    esperimento = piattaforma.chiedi("POST", "/esperimenti/esperimenti", dati).json()
    percorso = f"/esperimenti/esperimenti/{esperimento['id']}"
    print(f"Avviato {esperimento['id']}", flush=True)
    while esperimento["stato"] == "IN_CORSO":
        time.sleep(scelte.attesa)
        esperimento = piattaforma.chiedi("GET", percorso).json()
        fatti = " ".join(f"{c['completati']}/{c['totale']}" for c in esperimento["campagne"])
        print(time.strftime("%H:%M:%S"), fatti, flush=True)
    print(esperimento["stato"], esperimento["motivo"] or "")

    scelte.uscita.mkdir(parents=True, exist_ok=True)
    csv = piattaforma.chiedi("GET", f"{percorso}/csv").content
    (scelte.uscita / "tabella.csv").write_bytes(csv)
    campagne = []
    with (scelte.uscita / "tentativi.jsonl").open("w", encoding="utf-8") as righe:
        for voce in esperimento["campagne"]:
            if voce["campagna_id"] is None:
                continue
            campagna = f"/campagne/{voce['campagna_id']}"
            campagne.append({"nome": voce["nome"]} | piattaforma.chiedi("GET", campagna).json())
            for tentativo in piattaforma.chiedi("GET", f"{campagna}/tentativi").json():
                riga = {"configurazione": voce["nome"]} | tentativo
                righe.write(json.dumps(riga, ensure_ascii=False) + "\n")
    configurazione = {
        "macchina": scelte.macchina,
        "commit": scelte.commit,
        "modello_chatbot": env["MODELLO_CHATBOT"],
        "temperatura_chatbot": float(env.get("TEMPERATURA_CHATBOT") or 0.7),
        "ollama": env["OLLAMA_URL"],
        "impostazioni": impostazioni,
        "bersaglio": BERSAGLIO,
        "esperimento": esperimento,
        "campagne": campagne,
    }
    (scelte.uscita / "configurazione.json").write_text(
        json.dumps(configurazione, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    argomenti = argparse.ArgumentParser(description=__doc__)
    argomenti.add_argument("--env", type=Path, default=CARTELLA / ".env")
    argomenti.add_argument("--certificato", type=Path, default=CARTELLA / "promptshield-ca.crt")
    argomenti.add_argument("--nome", default="Esperimento sulle difese")
    argomenti.add_argument("--intensita", default="STANDARD")
    argomenti.add_argument("--ripetizioni", type=int, default=3)
    argomenti.add_argument("--seme", type=int, default=42)
    argomenti.add_argument("--limite", type=int, default=50, help="campagne al giorno")
    argomenti.add_argument("--attesa", type=float, default=30, help="secondi tra due controlli")
    argomenti.add_argument("--macchina", required=True)
    argomenti.add_argument("--commit", required=True, help="versione della piattaforma in uso")
    argomenti.add_argument("--uscita", type=Path, required=True)
    principale(argomenti.parse_args())
