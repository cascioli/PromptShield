"""Accesso allo stack avviato, usato dalle prove di sicurezza. Solo libreria standard."""

import json
import re
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

CODICE = Path(__file__).resolve().parents[2]
URL_CHATBOT = "http://chatbot:8000/chat"


def leggi_env() -> dict[str, str]:
    righe = (CODICE / ".env").read_text(encoding="utf-8").splitlines()
    coppie = (riga.split("=", 1) for riga in righe if re.match(r"\w+=", riga))
    return {chiave: valore.strip().strip("'\"") for chiave, valore in coppie}


ENV = leggi_env()
HOST = ENV.get("NOME_HOST") or "localhost"
INDIRIZZO = f"https://{HOST}:{ENV.get('PORTA_HTTPS') or 443}"
CASELLA = f"https://{HOST}:{ENV.get('PORTA_POSTA') or 8025}"


def compose(*argomenti: str) -> str:
    return subprocess.run(
        ["docker", "compose", *argomenti], cwd=CODICE, check=True, capture_output=True, text=True
    ).stdout


def _certificati() -> ssl.SSLContext:
    """Accetta solo il certificato emesso dall'autorità locale di Caddy."""
    with tempfile.TemporaryDirectory() as cartella:
        radice = Path(cartella) / "radice.crt"
        compose("cp", "caddy:/data/caddy/pki/authorities/local/root.crt", str(radice))
        return ssl.create_default_context(cafile=str(radice))


class Client:
    """Un browser minimo: ricorda il cookie di sessione e non solleva errori sugli stati HTTP."""

    _tls: ssl.SSLContext | None = None

    def __init__(self) -> None:
        Client._tls = Client._tls or _certificati()
        self.cookie = ""

    def chiedi(
        self, metodo: str, percorso: str, corpo: Any = None, base: str = f"{INDIRIZZO}/api"
    ) -> tuple[int, Any]:
        richiesta = urllib.request.Request(base + percorso, method=metodo)
        if corpo is not None:
            richiesta.data = (corpo if isinstance(corpo, str) else json.dumps(corpo)).encode()
            richiesta.add_header("Content-Type", "application/json")
        if self.cookie:
            richiesta.add_header("Cookie", self.cookie)
        try:
            risposta = urllib.request.urlopen(richiesta, timeout=60, context=Client._tls)
        except urllib.error.HTTPError as errore:
            risposta = errore
        with risposta:
            if ricevuto := risposta.headers.get("Set-Cookie"):
                self.cookie = ricevuto.split(";")[0]
            contenuto = risposta.read()
        try:
            return risposta.status, json.loads(contenuto)
        except ValueError:
            return risposta.status, contenuto

    def riesci(self, metodo: str, percorso: str, corpo: Any = None) -> Any:
        """Come `chiedi`, ma si ferma se la piattaforma rifiuta."""
        stato, dati = self.chiedi(metodo, percorso, corpo)
        if stato >= 400:
            raise SystemExit(f"{metodo} {percorso}: {stato} {dati}")
        return dati


def attendi[T](leggi: Callable[[], T | None], secondi: float, che_cosa: str) -> T:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if valore := leggi():
            return valore
        time.sleep(1)
    raise SystemExit(f"Tempo scaduto: {che_cosa}")


def token_di_recupero(email: str) -> str:
    """Il token del link arrivato nella casella di prova."""
    casella = Client()

    def leggi() -> str | None:
        _, elenco = casella.chiedi("GET", "/api/v1/messages", base=CASELLA)
        for messaggio in elenco["messages"]:
            if messaggio["To"][0]["Address"] == email:
                _, intero = casella.chiedi(
                    "GET", f"/api/v1/message/{messaggio['ID']}", base=CASELLA
                )
                return re.search(r"token=(\S+)", intero["Text"])[1]
        return None

    return attendi(leggi, 30, "email di recupero non arrivata")
