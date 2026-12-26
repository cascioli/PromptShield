#!/bin/sh
# Vulnerabilità note nelle dipendenze (RNF-SIC-09), da qualunque cartella:
#     codice/prove/sicurezza/dipendenze.sh [LIVELLI]
# Confronta le versioni bloccate in uv.lock e nei package-lock.json, comprese quelle usate solo per lo
# sviluppo, con l'archivio di Trivy scaricato al momento. Uscita 1 se ne trova di livello alto o
# critico. LIVELLI cambia i livelli cercati: ad esempio LOW,MEDIUM,HIGH,CRITICAL.
# Serve Docker.
set -eu
cd "$(dirname "$0")/../.."
exec docker run --rm \
  -v "$PWD/backend/uv.lock:/codice/backend/uv.lock:ro" \
  -v "$PWD/interfaccia/package-lock.json:/codice/interfaccia/package-lock.json:ro" \
  -v "$PWD/prove/browser/package-lock.json:/codice/prove/browser/package-lock.json:ro" \
  aquasec/trivy:0.77.0 fs --quiet --scanners vuln --include-dev-deps \
  --severity "${1:-HIGH,CRITICAL}" --exit-code 1 /codice
