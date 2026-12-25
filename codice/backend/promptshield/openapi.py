"""Stampa il documento OpenAPI senza avviare la piattaforma: `python -m promptshield.openapi`."""

import json

from promptshield.app import crea_app
from promptshield.configurazione import Configurazione

if __name__ == "__main__":
    app = crea_app(Configurazione(database_url="", modello_giudice="", modello_chatbot=""))
    print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))
