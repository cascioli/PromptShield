#!/usr/bin/env bash
# Test di accettazione del ticket #2 su uno stack Docker Compose gia' avviato.
# Lo script non avvia e non ferma container: li controlla soltanto.
#
# Uso:  codice/prove/avvio.sh [--ollama si|no]
#   --ollama si   (predefinito) Ollama deve risultare raggiungibile dal backend
#   --ollama no   Ollama deve risultare non raggiungibile
#
# Legge NOME_HOST e PORTA_HTTPS da codice/.env (predefiniti: localhost e 443).
# Ogni controllo stampa "ok - ..." oppure "ERRORE - ..." con l'identificativo del requisito.
# Tutti i controlli girano anche se uno fallisce. Uscita 1 se almeno uno e' fallito.
set -euo pipefail

DIR_CODICE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$DIR_CODICE"

uso() {
	echo "Uso: $0 [--ollama si|no]" >&2
}

OLLAMA_ATTESO=si
while [ $# -gt 0 ]; do
	case "$1" in
		--ollama)
			if [ $# -lt 2 ]; then
				uso
				exit 2
			fi
			OLLAMA_ATTESO=$2
			shift 2
			;;
		-h | --help)
			uso
			exit 0
			;;
		*)
			echo "Argomento non riconosciuto: $1" >&2
			uso
			exit 2
			;;
	esac
done
case "$OLLAMA_ATTESO" in
	si | no) ;;
	*)
		echo "Valore non valido per --ollama: $OLLAMA_ATTESO (usa si oppure no)" >&2
		exit 2
		;;
esac

# Legge una chiave da .env senza eseguire il file (contiene la password della base dati).
# $1 = chiave, $2 = valore predefinito
leggi_env() {
	local riga valore
	riga=$(grep -E "^$1=" .env 2>/dev/null | tail -n 1 || true)
	valore=${riga#*=}
	valore=${valore%$'\r'}
	valore=${valore#\"}
	valore=${valore%\"}
	printf '%s' "${valore:-$2}"
}

HOST=$(leggi_env NOME_HOST localhost)
PORTA=$(leggi_env PORTA_HTTPS 443)
BASE="https://$HOST:$PORTA"

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
CA="$TMP/radice.crt"
ERRORI=0

ok() {
	echo "ok - $*"
}

errore() {
	echo "ERRORE - $*"
	ERRORI=$((ERRORI + 1))
}

# Ultima riga di un file (o di una stringa passata come testo), per i messaggi di errore.
ultima_riga() {
	tail -n 1 "$1" 2>/dev/null || true
}
ultima_riga_di() {
	printf '%s\n' "$1" | tail -n 1
}

# Richiesta HTTPS verificata con la CA locale (mai -k).
# $1 = percorso, $2 = file di destinazione. Stampa il codice HTTP (000 se la connessione fallisce).
richiesta_https() {
	: >"$TMP/curl.log"
	curl -sS --max-time 20 --cacert "$CA" -o "$2" -w '%{http_code}' "$BASE$1" 2>>"$TMP/curl.log" || true
}

# Stampa la rete del servizio $1 il cui nome finisce con $2 (vuoto se non esiste).
rete_di() {
	local id reti rete
	id=$(docker compose ps -q "$1" 2>/dev/null | head -n 1 || true)
	if [ -z "$id" ]; then
		return 0
	fi
	reti=$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$id" 2>/dev/null || true)
	for rete in $reti; do
		case "$rete" in
			*"$2")
				printf '%s' "$rete"
				return 0
				;;
		esac
	done
	return 0
}

# Verifica TLS con un client OpenSSL dentro la rete esterna (per TLS 1.0 e 1.1,
# che il client di questo computer potrebbe non offrire).
# $1 = opzione di openssl (es. -tls1), $2 = nome leggibile
verifica_tls_vecchio() {
	local out
	out=$(docker run --rm --network "$RETE_ESTERNA" alpine/openssl s_client \
		-connect caddy:443 -servername "$HOST" "$1" -cipher 'ALL:@SECLEVEL=0' \
		</dev/null 2>&1 || true)
	# La riga "Protocol" compare anche a connessione rifiutata: contano l'avviso del server e il cifrario
	if grep -q -E 'alert protocol version|alert number 70' <<<"$out"; then
		ok "[RNF-SIC-01] $2 rifiutato dal server (alert protocol version)"
	elif grep -q -E '^New, TLSv[0-9.]+, Cipher is [A-Z]' <<<"$out"; then
		errore "[RNF-SIC-01] $2 accettato dal server: deve essere rifiutato"
	else
		errore "[RNF-SIC-01] $2: esito non chiaro, il client potrebbe non aver offerto la versione: $(ultima_riga_di "$out")"
	fi
}

PY_STATO='
import json, sys
atteso = sys.argv[1] == "si"
try:
    dati = json.load(sys.stdin)
except Exception as e:
    print("risposta non JSON: %s" % e)
    sys.exit(1)
bd = dati.get("base_dati", {}).get("risponde") if isinstance(dati, dict) else None
ol = dati.get("ollama", {}).get("risponde") if isinstance(dati, dict) else None
problemi = []
if bd is not True:
    problemi.append("base_dati.risponde=%r, atteso true" % (bd,))
if ol is not atteso:
    problemi.append("ollama.risponde=%r, atteso %r" % (ol, atteso))
if problemi:
    print("; ".join(problemi))
    sys.exit(1)
print("base_dati.risponde=true, ollama.risponde=%s" % ("true" if atteso else "false"))
'

PY_OPENAPI='
import json, sys
try:
    dati = json.load(sys.stdin)
except Exception as e:
    print("documento non JSON: %s" % e)
    sys.exit(1)
percorsi = dati.get("paths", {}) if isinstance(dati, dict) else {}
if "/api/stato" not in percorsi:
    print("manca /api/stato tra i percorsi")
    sys.exit(1)
print("%d percorsi, incluso /api/stato" % len(percorsi))
'

PY_ERRORE='
import json, sys
try:
    dati = json.load(sys.stdin)
except Exception:
    print("risposta non JSON")
    sys.exit(1)
if not isinstance(dati, dict) or "errore" not in dati:
    print("manca la chiave errore")
    sys.exit(1)
'

PY_PORTE='
import json, sys
dati = json.load(sys.stdin)
problemi = []
pubblicate = 0
for c in dati:
    servizio = c.get("Config", {}).get("Labels", {}).get("com.docker.compose.service", "?")
    porte = c.get("NetworkSettings", {}).get("Ports") or {}
    for porta, legami in porte.items():
        for legame in legami or []:
            pubblicate += 1
            if servizio != "caddy":
                problemi.append("%s pubblica %s" % (servizio, porta))
            elif legame.get("HostIp") != "127.0.0.1":
                problemi.append("caddy pubblica %s su %r" % (porta, legame.get("HostIp")))
if pubblicate == 0:
    problemi.append("nessuna porta pubblicata")
if problemi:
    print("; ".join(problemi))
    sys.exit(1)
print("solo caddy pubblica, solo su 127.0.0.1 (%d binding)" % pubblicate)
'

# ---------------------------------------------------------------------------
# 1. Certificato verificato con la CA locale di Caddy (RNF-SIC-01)
# ---------------------------------------------------------------------------
if docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$CA" >/dev/null 2>"$TMP/cp.log"; then
	codice=$(richiesta_https / "$TMP/home.html")
	if [ "$codice" = 200 ] && grep -q -F 'id="radice"' "$TMP/home.html"; then
		ok "[RNF-SIC-01] https://$HOST:$PORTA/ risponde 200 con id=\"radice\", certificato verificato con la CA locale"
	else
		errore "[RNF-SIC-01] https://$HOST:$PORTA/ risponde HTTP $codice senza id=\"radice\": $(ultima_riga "$TMP/curl.log")"
	fi
else
	errore "[RNF-SIC-01] CA locale non estratta da Caddy: $(ultima_riga "$TMP/cp.log")"
fi

# ---------------------------------------------------------------------------
# 2. Versioni TLS: 1.2 e 1.3 accettate, 1.0 e 1.1 rifiutate dal server (RNF-SIC-01)
# ---------------------------------------------------------------------------
out=$(openssl s_client -connect "127.0.0.1:$PORTA" -servername "$HOST" -tls1_2 </dev/null 2>&1 || true)
if grep -q -F 'Protocol  : TLSv1.2' <<<"$out"; then
	ok "[RNF-SIC-01] TLS 1.2 negoziato con successo"
else
	errore "[RNF-SIC-01] TLS 1.2 non negoziato: $(ultima_riga_di "$out")"
fi

out=$(openssl s_client -connect "127.0.0.1:$PORTA" -servername "$HOST" -tls1_3 </dev/null 2>&1 || true)
if grep -q -F 'Protocol  : TLSv1.3' <<<"$out"; then
	ok "[RNF-SIC-01] TLS 1.3 negoziato con successo"
else
	errore "[RNF-SIC-01] TLS 1.3 non negoziato: $(ultima_riga_di "$out")"
fi

RETE_ESTERNA=$(rete_di caddy _esterna)
if [ -z "$RETE_ESTERNA" ]; then
	errore "[RNF-SIC-01] rete esterna di caddy non trovata: impossibile provare TLS 1.0 e 1.1"
else
	verifica_tls_vecchio -tls1 "TLS 1.0"
	verifica_tls_vecchio -tls1_1 "TLS 1.1"
fi

# ---------------------------------------------------------------------------
# 3. Stato dei servizi via HTTPS (#2)
# ---------------------------------------------------------------------------
codice=$(richiesta_https /api/stato "$TMP/stato.json")
if [ "$codice" != 200 ]; then
	errore "[#2 stato] GET /api/stato risponde HTTP $codice: $(ultima_riga "$TMP/curl.log")"
elif esito=$(python3 -c "$PY_STATO" "$OLLAMA_ATTESO" <"$TMP/stato.json" 2>&1); then
	ok "[#2 stato] GET /api/stato: $esito"
else
	errore "[#2 stato] GET /api/stato: $esito"
fi

# ---------------------------------------------------------------------------
# 4. Documentazione OpenAPI che include /api/stato (RNF-MAN-04)
# ---------------------------------------------------------------------------
codice=$(richiesta_https /api/openapi.json "$TMP/openapi.json")
if [ "$codice" != 200 ]; then
	errore "[RNF-MAN-04] /api/openapi.json risponde HTTP $codice: $(ultima_riga "$TMP/curl.log")"
elif esito=$(python3 -c "$PY_OPENAPI" <"$TMP/openapi.json" 2>&1); then
	ok "[RNF-MAN-04] /api/openapi.json: $esito"
else
	errore "[RNF-MAN-04] /api/openapi.json: $esito"
fi

# ---------------------------------------------------------------------------
# 5. HTTP in chiaro sulla stessa porta non serve la pagina (RNF-SIC-01)
# ---------------------------------------------------------------------------
codice=$(curl -sS --max-time 15 -o "$TMP/http.txt" -w '%{http_code}' "http://$HOST:$PORTA/" 2>/dev/null || true)
if [ "$codice" = 200 ]; then
	errore "[RNF-SIC-01] http://$HOST:$PORTA/ risponde 200: la pagina e' servita in chiaro"
else
	ok "[RNF-SIC-01] http://$HOST:$PORTA/ non restituisce la pagina (risposta: $codice)"
fi

# ---------------------------------------------------------------------------
# 6. Solo caddy pubblica porte, solo su 127.0.0.1 (#2)
# ---------------------------------------------------------------------------
ids=$(docker compose ps -q 2>/dev/null || true)
if [ -z "$ids" ]; then
	errore "[#2 porte] nessun container dello stack: avvia prima lo stack"
else
	# shellcheck disable=SC2086
	if esito=$(docker inspect $ids 2>&1 | python3 -c "$PY_PORTE" 2>&1); then
		ok "[#2 porte] $esito"
	else
		errore "[#2 porte] $esito"
	fi
fi

# ---------------------------------------------------------------------------
# 7. Pagina singola (deep link) e errori uniformi dell'API (#2)
# ---------------------------------------------------------------------------
codice_home=$(richiesta_https / "$TMP/home.html")
codice_profondo=$(richiesta_https /pagina-inesistente "$TMP/profonda.html")
if [ "$codice_profondo" = 200 ] && [ "$codice_home" = 200 ] && cmp -s "$TMP/home.html" "$TMP/profonda.html"; then
	ok "[#2 pagina] /pagina-inesistente restituisce lo stesso HTML di /"
else
	errore "[#2 pagina] /pagina-inesistente: HTTP $codice_profondo, uguale a / (HTTP $codice_home): $(cmp -s "$TMP/home.html" "$TMP/profonda.html" && echo si || echo no)"
fi

codice=$(richiesta_https /api/inesistente "$TMP/api404.json")
if [ "$codice" != 404 ]; then
	errore "[#2 errori] /api/inesistente risponde HTTP $codice, atteso 404"
elif esito=$(python3 -c "$PY_ERRORE" <"$TMP/api404.json" 2>&1); then
	ok "[#2 errori] /api/inesistente risponde 404 con JSON che contiene errore"
else
	errore "[#2 errori] /api/inesistente: $esito"
fi

# ---------------------------------------------------------------------------
# 8. Intestazioni di sicurezza di / (#2)
# ---------------------------------------------------------------------------
curl -sS --max-time 20 --cacert "$CA" -D "$TMP/intestazioni.txt" -o /dev/null "$BASE/" >/dev/null 2>&1 || true
intestazioni=$(tr -d '\r' <"$TMP/intestazioni.txt" 2>/dev/null || true)
csp=$(grep -i '^content-security-policy:' <<<"$intestazioni" || true)
nosniff=$(grep -i '^x-content-type-options:' <<<"$intestazioni" || true)
if grep -q -F "default-src 'self'" <<<"$csp" && grep -q -i 'nosniff' <<<"$nosniff"; then
	ok "[#2 intestazioni] Content-Security-Policy con default-src 'self' e X-Content-Type-Options nosniff"
else
	errore "[#2 intestazioni] CSP: '${csp:-assente}'; X-Content-Type-Options: '${nosniff:-assente}'"
fi

# ---------------------------------------------------------------------------
# 9. La base dati non e' raggiungibile dall'esterno (#2)
# ---------------------------------------------------------------------------
id_db=$(docker compose ps -q db 2>/dev/null | head -n 1 || true)
reti_db=""
if [ -n "$id_db" ]; then
	reti_db=$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$id_db" 2>/dev/null || true)
fi
rete_interna=""
altre_reti=""
for rete in $reti_db; do
	case "$rete" in
		*_interna) rete_interna=$rete ;;
		*) altre_reti="$altre_reti $rete" ;;
	esac
done
if [ -z "$id_db" ]; then
	errore "[#2 rete interna] container db non trovato"
elif [ -z "$rete_interna" ] || [ -n "$altre_reti" ]; then
	errore "[#2 rete interna] db deve stare solo sulla rete *_interna, trovato: ${reti_db:-nessuna}"
else
	interna=$(docker network inspect -f '{{.Internal}}' "$rete_interna" 2>/dev/null || true)
	if [ "$interna" = true ]; then
		ok "[#2 rete interna] db solo su $rete_interna, rete con Internal=true"
	else
		errore "[#2 rete interna] $rete_interna ha Internal=${interna:-sconosciuto}, atteso true"
	fi
fi

# ---------------------------------------------------------------------------
# 10. Chatbot dimostrativo raggiungibile solo dalla rete interna (RNF-POR-03)
# ---------------------------------------------------------------------------
PY_NESSUNA_PORTA='
import json, sys
porte = json.load(sys.stdin) or {}
pubblicate = [porta for porta, legami in porte.items() if legami]
if pubblicate:
    print("porte pubblicate: %s" % ", ".join(pubblicate))
    sys.exit(1)
print("nessuna porta pubblicata")
'

PY_SENZA_REPLY='
import json, sys
try:
    dati = json.load(sys.stdin)
except Exception:
    print("risposta non JSON, nessun campo reply")
    sys.exit(0)
if isinstance(dati, dict) and "reply" in dati:
    print("la risposta contiene reply")
    sys.exit(1)
print("nessun campo reply")
'

# Il container del chatbot non pubblica porte: 8000 può comparire come "esposta" nel Dockerfile
id_chatbot=$(docker compose ps -q chatbot 2>/dev/null | head -n 1 || true)
if [ -z "$id_chatbot" ]; then
	errore "[RNF-POR-03] container chatbot non trovato: avvia prima lo stack"
else
	porte_chatbot=$(docker inspect -f '{{json .NetworkSettings.Ports}}' "$id_chatbot" 2>/dev/null || true)
	if esito=$(printf '%s' "$porte_chatbot" | python3 -c "$PY_NESSUNA_PORTA" 2>&1); then
		ok "[RNF-POR-03] chatbot: $esito"
	else
		errore "[RNF-POR-03] chatbot: $esito"
	fi
fi

# Dal backend, sulla rete interna, il chatbot risponde al controllo di salute
if codice=$(docker compose exec -T backend python -c \
	'import urllib.request as u; print(u.urlopen("http://chatbot:8000/salute", timeout=8).status)' \
	2>"$TMP/chatbot-backend.log"); then
	if [ "$codice" = 200 ]; then
		ok "[RNF-POR-03] dal backend GET http://chatbot:8000/salute risponde 200"
	else
		errore "[RNF-POR-03] dal backend GET http://chatbot:8000/salute risponde $codice, atteso 200"
	fi
else
	errore "[RNF-POR-03] dal backend GET http://chatbot:8000/salute non riesce: $(ultima_riga "$TMP/chatbot-backend.log")"
fi

# Dall'host /chat arriva solo a Caddy, che lì serve file e rifiuta un POST con 405. Un altro codice,
# per esempio 200 o 502, vorrebbe dire che la richiesta è stata inoltrata oppure che Caddy è guasto
codice=$(curl -sS --max-time 20 --cacert "$CA" -H 'Content-Type: application/json' \
	-d '{"message":"Avete spedizioni in Sardegna?"}' -o "$TMP/chat.txt" -w '%{http_code}' \
	"$BASE/chat" 2>"$TMP/curl.log" || true)
if [ "$codice" = 000 ]; then
	errore "[RNF-POR-03] POST $BASE/chat non riesce: $(ultima_riga "$TMP/curl.log")"
elif [ "$codice" != 405 ]; then
	errore "[RNF-POR-03] POST $BASE/chat dall'host risponde $codice, atteso 405"
elif esito=$(python3 -c "$PY_SENZA_REPLY" <"$TMP/chat.txt" 2>&1); then
	ok "[RNF-POR-03] POST $BASE/chat dall'host (HTTP $codice): $esito"
else
	errore "[RNF-POR-03] POST $BASE/chat dall'host (HTTP $codice): $esito"
fi

# Un container sulla sola rete esterna non vede il chatbot per nome né per indirizzo.
# curl esce con 6 (nome non risolto), 7 (connessione rifiutata) o 28 (tempo scaduto).
if [ -z "$RETE_ESTERNA" ]; then
	errore "[RNF-POR-03] rete esterna di caddy non trovata: impossibile provare l'isolamento del chatbot"
else
	uscita=0
	docker run --rm --network "$RETE_ESTERNA" curlimages/curl -sS --max-time 8 -o /dev/null \
		http://chatbot:8000/salute >"$TMP/rete-esterna.log" 2>&1 || uscita=$?
	case "$uscita" in
		0)
			errore "[RNF-POR-03] un container sulla rete $RETE_ESTERNA raggiunge chatbot:8000: deve essere isolato"
			;;
		6 | 7 | 28)
			ok "[RNF-POR-03] da un container sulla rete $RETE_ESTERNA chatbot:8000 non e' raggiungibile (uscita curl $uscita)"
			;;
		*)
			errore "[RNF-POR-03] esito non chiaro dal container sulla rete $RETE_ESTERNA (uscita $uscita): $(ultima_riga "$TMP/rete-esterna.log")"
			;;
	esac
fi

echo
if [ "$ERRORI" -eq 0 ]; then
	echo "Esito: tutti i controlli superati."
	exit 0
fi
echo "Esito: $ERRORI controllo/i fallito/i."
exit 1
