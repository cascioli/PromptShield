#!/usr/bin/env bash
# Apre temporaneamente la piattaforma su Internet per i test con gli utenti a distanza (#25).
# Usa un'installazione separata, con una base dati vuota: quella normale non viene toccata.
#
#   prove/accesso-remoto/avvia.sh nome.dyndns.org   avvia, prepara l'account e stampa il link
#   prove/accesso-remoto/avvia.sh ferma             chiude l'accesso, conserva i dati
#   prove/accesso-remoto/avvia.sh elimina           cancella l'installazione e tutti i suoi dati
set -euo pipefail

CARTELLA=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$CARTELLA/../.."
ENV=.env.remoto
export PORTA_ESTERNA=${PORTA_ESTERNA:-8444}

leggi() { sed -n "s/^$1=//p" "$ENV"; }
copia() {
	CODICE_INVITO=$(leggi CODICE_INVITO) docker compose --env-file "$ENV" -p promptshield-remoto \
		-f compose.yaml -f prove/accesso-remoto/compose.yaml "$@"
}

case "${1:-}" in
	"" | -*)
		sed -n '2,8p' "${BASH_SOURCE[0]}"
		exit 2
		;;
	ferma)
		copia stop
		echo "Accesso chiuso. I dati restano: per riaprire, ripeti il comando di avvio."
		exit
		;;
	elimina)
		read -r -p "Cancello l'installazione dei test e tutti i suoi dati. Scrivi ELIMINA per confermare: " conferma
		[ "$conferma" = ELIMINA ] || exit 1
		copia down --volumes
		rm -f "$ENV"
		exit
		;;
esac

NOME=$1
if [ ! -f "$ENV" ]; then
	umask 077
	OLLAMA=(-e "")
	# Ollama già attivo sul computer con i due modelli: usa la GPU ed evita di scaricarli
	installati=$(curl -fsS -m 3 http://127.0.0.1:11434/api/tags 2>/dev/null || true)
	if [[ $installati == *'"ministral-3:8b"'* && $installati == *'"llama3.2:3b"'* ]]; then
		OLLAMA=(-e "s/^COMPOSE_PROFILES=.*/COMPOSE_PROFILES=/"
			-e "s|^OLLAMA_URL=.*|OLLAMA_URL=http://host.docker.internal:11434|")
	fi
	sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" \
		-e "s|^CHIAVE_CIFRATURA=.*|CHIAVE_CIFRATURA=$(openssl rand -base64 32)|" \
		-e "s/^AMMINISTRATORE_EMAIL=.*/AMMINISTRATORE_EMAIL=admin@example.org/" \
		-e "s/^AMMINISTRATORE_PASSWORD=.*/AMMINISTRATORE_PASSWORD=$(openssl rand -hex 16)/" \
		-e "s/^CONTATTO_INFORMATIVA=.*/CONTATTO_INFORMATIVA=${CONTATTO:-simone@casciolistudio.it}/" \
		"${OLLAMA[@]}" .env.example > "$ENV"
	{
		echo "CODICE_INVITO=$(openssl rand -hex 12)"
		echo "PASSWORD_PREPARAZIONE=lampada-$(openssl rand -hex 4)"
	} >> "$ENV"
fi
sed -i.bak -e "s/^NOME_HOST=.*/NOME_HOST=$NOME/" "$ENV" && rm -f "$ENV.bak"

copia up -d --build --wait
echo "Preparo l'account con il report da leggere (qualche minuto)…"
copia exec -T -e PASSWORD_PREPARAZIONE="$(leggi PASSWORD_PREPARAZIONE)" backend python - < "$CARTELLA/prepara.py"

cat <<FINE

Link di invito, da mandare a Gianluca e Alessandro:
  https://$NOME/invito/$(leggi CODICE_INVITO)

Account di preparazione, da dare a voce:
  preparazione@example.org
  $(leggi PASSWORD_PREPARAZIONE)

Il router deve inoltrare la porta esterna 443 (TCP) alla porta $PORTA_ESTERNA di questo computer.
Prova il link dal telefono con il Wi-Fi spento. Al primo avvio il certificato può richiedere un minuto.
Tra una sessione e l'altra chiudi l'accesso: prove/accesso-remoto/avvia.sh ferma
FINE
