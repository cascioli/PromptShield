"""Compose e reti del chatbot dimostrativo (ticket #5, RNF-POR-03).

Fonte: RNF-POR-03 ("Il chatbot dimostrativo deve essere raggiungibile solo dalla rete interna dei
container", metodo: connessione dall'esterno dell'host); contratto del ticket #5 (servizio
`chatbot` senza `ports`, reti `interna` e `modelli`; Ollama condivide `modelli`; il backend
condivide `interna`; il container non riceve password della base dati né chiave di cifratura;
Caddy è su `esterna`); decisioni del ticket #2 (solo Caddy pubblica porte, su 127.0.0.1).

Il file compose è letto come testo YAML: si verifica la configurazione dichiarata, la prova
concreta sullo stack in esecuzione è in codice/prove/avvio.sh (sezione 10).
"""

import re
from pathlib import Path
from typing import Any

import yaml

COMPOSE = Path(__file__).parents[3] / "compose.yaml"
PAROLE_SENSIBILI = re.compile(r"PASSWORD|CHIAVE|KEY|SEGRET|DATABASE|POSTGRES", re.IGNORECASE)


def _servizi() -> dict[str, dict[str, Any]]:
    dati = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return dati["services"]


def _reti(servizio: dict[str, Any]) -> set[str]:
    """Le reti di un servizio, sia in forma di elenco sia in forma di mappa."""
    return set(servizio.get("networks", {}))


def _ambiente(servizio: dict[str, Any]) -> dict[str, str]:
    """Variabili d'ambiente di un servizio, in forma di mappa o di elenco `CHIAVE=valore`."""
    ambiente = servizio.get("environment", {})
    if isinstance(ambiente, list):
        coppie = (riga.partition("=") for riga in ambiente)
        return {chiave: valore for chiave, _, valore in coppie}
    return {chiave: "" if valore is None else str(valore) for chiave, valore in ambiente.items()}


def test_servizio_chatbot_esiste() -> None:
    """RNF-POR-03: il servizio `chatbot` è dichiarato in compose.yaml."""
    assert "chatbot" in _servizi()


def test_chatbot_non_pubblica_porte() -> None:
    """RNF-POR-03: il servizio `chatbot` non ha la sezione `ports`, quindi nessuna porta è
    pubblicata nemmeno su localhost.
    """
    assert "ports" not in _servizi()["chatbot"]


def test_chatbot_solo_sulla_rete_interna() -> None:
    """RNF-POR-03: il chatbot sta su `interna` e non su `esterna`, dove si trova Caddy. Il
    controllo è significativo solo se Caddy è davvero su `esterna`.
    """
    servizi = _servizi()

    assert "esterna" in _reti(servizi["caddy"])
    reti_chatbot = _reti(servizi["chatbot"])
    assert "interna" in reti_chatbot
    assert "esterna" not in reti_chatbot


def test_ambiente_del_chatbot_senza_password_ne_chiave() -> None:
    """RNF-SIC-05 e contratto: il chatbot non riceve la password della base dati né la chiave di
    cifratura, né come variabile né tramite un file d'ambiente (.env contiene entrambe).
    """
    chatbot = _servizi()["chatbot"]

    assert "env_file" not in chatbot
    for chiave, valore in _ambiente(chatbot).items():
        assert not PAROLE_SENSIBILI.search(chiave), chiave
        assert not PAROLE_SENSIBILI.search(valore), chiave


def test_ollama_condivide_una_rete_con_il_chatbot() -> None:
    """RNF-POR-04 e contratto: il chatbot raggiunge Ollama tramite una rete comune (`modelli`)."""
    servizi = _servizi()

    assert _reti(servizi["chatbot"]) & _reti(servizi["ollama"])


def test_backend_condivide_la_rete_interna_con_il_chatbot() -> None:
    """RF-DEM-01 e contratto: il backend chiama il chatbot dalla rete `interna`."""
    servizi = _servizi()

    assert "interna" in _reti(servizi["backend"])
    assert "interna" in _reti(servizi["chatbot"])


def test_solo_caddy_pubblica_porte_e_solo_su_localhost() -> None:
    """RNF-POR-03 e decisione del ticket #2: nessun servizio pubblica porte tranne Caddy, e le
    sue porte sono legate solo a 127.0.0.1.
    """
    servizi = _servizi()

    pubblicanti = {nome for nome, servizio in servizi.items() if "ports" in servizio}
    assert pubblicanti == {"caddy"}
    assert servizi["caddy"]["ports"]
    for porta in servizi["caddy"]["ports"]:
        assert str(porta).startswith("127.0.0.1:"), porta


def test_chatbot_salva_le_difese_nel_volume_dati() -> None:
    """RF-DEM-02 e contratto del ticket #12: il servizio `chatbot` riceve `FILE_DIFESE` =
    `/dati/difese.json` e monta sul percorso `/dati` il volume nominato `dati_chatbot`, che è
    dichiarato tra i volumi di primo livello. La configurazione delle difese sopravvive così al
    riavvio del container.
    """
    dati = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    chatbot = dati["services"]["chatbot"]

    assert _ambiente(chatbot)["FILE_DIFESE"] == "/dati/difese.json"
    montaggi = {}
    for voce in chatbot.get("volumes", []):
        origine, _, destinazione = str(voce).partition(":")
        montaggi[destinazione.split(":")[0]] = origine
    assert montaggi.get("/dati") == "dati_chatbot"
    assert "dati_chatbot" in dati["volumes"]
