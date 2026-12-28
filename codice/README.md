# Avvio di PromptShield

La piattaforma è eseguita per intero sul proprio computer, in container Docker, e risponde solo da quel computer.

## Che cosa serve

- Docker con Compose 2.24 o successivo (Docker Desktop su macOS e Windows)
- 4 core, 16 GB di RAM e 30 GB di disco liberi. Con 4 core e senza GPU scegli `gemma4:e2b` come giudice in `.env` (`MODELLO_GIUDICE`): quello predefinito può essere troppo lento ([misure](../docs/prestazioni.md#prova-su-un-computer-vero-da-4-core))
- connessione a Internet al primo avvio, per scaricare immagini e modelli

## Avvio

Dalla cartella `codice/`:

1. Copia il file di configurazione e compila i valori indicati come "da compilare":

   ```sh
   cp .env.example .env
   ```

   Sono la password della base dati, la chiave che cifra i dati riservati dei bersagli, le credenziali del primo amministratore e il contatto mostrato nell'informativa sulla privacy. Le credenziali dell'amministratore servono solo al primo avvio: dopo si possono svuotare.

   Se la porta 443 è occupata, cambia `PORTA_HTTPS`.

2. Avvia tutto con un comando:

   ```sh
   docker compose up -d --build --wait
   ```

   Al primo avvio i modelli linguistici sono scaricati in secondo piano. La pagina iniziale indica quali mancano ancora; il progresso si legge con `docker compose logs -f ollama`.

3. Rendi attendibile il certificato locale, come spiegato sotto, poi apri <https://localhost>. Se hai cambiato la porta, aggiungila all'indirizzo: ad esempio `https://localhost:8443`.

## Rendere attendibile il certificato

Il certificato HTTPS è emesso da un'autorità creata al primo avvio sul tuo computer: il browser non la conosce e mostra un avviso finché non la aggiungi. La chiave dell'autorità resta nel volume `dati_caddy` e non esce dal computer.

Estrai il certificato dell'autorità:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt promptshield-ca.crt
```

Poi aggiungilo a quelli attendibili:

- **macOS** (Chrome, Edge, Safari)

  ```sh
  security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db promptshield-ca.crt
  ```

- **Windows** (Chrome, Edge), in PowerShell

  ```powershell
  Import-Certificate -FilePath promptshield-ca.crt -CertStoreLocation Cert:\CurrentUser\Root
  ```

- **Linux** (Chrome, Edge), con il pacchetto `libnss3-tools`

  ```sh
  certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n PromptShield -i promptshield-ca.crt
  ```

- **Firefox**, su ogni sistema: Impostazioni, Privacy e sicurezza, Certificati, Mostra certificati, Autorità, Importa; scegli il file e spunta l'attendibilità per i siti web.

Riavvia il browser. Per togliere l'autorità basta eliminare "Caddy Local Authority" dallo stesso archivio. Se elimini il volume `dati_caddy` ne viene creata una nuova e il passaggio va ripetuto.

## Usare Ollama installato sull'host

Su un computer con GPU non accessibile ai container, ad esempio un Mac con Apple Silicon, conviene usare Ollama installato direttamente sull'host:

1. scarica i modelli scelti con `ollama pull`;
2. in `.env` imposta `COMPOSE_PROFILES=` (vuoto), `OLLAMA_URL=http://host.docker.internal:11434` e, se vuoi, altri modelli in `MODELLO_GIUDICE` e `MODELLO_CHATBOT`;
3. riavvia con lo stesso comando.

Usa solo modelli eseguiti sul computer. Quelli "cloud" girano sui server di Ollama, che riceverebbero messaggi e risposte delle campagne: la piattaforma non li elenca, li segnala come mancanti e non invia loro nulla, anche se li scrivi in `.env`. Per disattivarli anche in Ollama avvialo con `OLLAMA_NO_CLOUD=1`.

Su Linux Ollama deve ascoltare anche sulla rete di Docker (`OLLAMA_HOST=0.0.0.0`): in quel caso proteggi la porta 11434 con il firewall.

## Pannello di amministrazione

Chi accede con un account amministratore trova nel menu la voce "Amministrazione". Da lì si cambiano attacchi, trasformazioni, rubriche del giudice, testi del report, limiti, soglie e modello del giudice; si sospendono e riattivano gli utenti; si consulta il registro di audit.

Ogni modifica al catalogo crea una versione nuova: le campagne già avviate continuano con la loro. Il modello del giudice si sceglie tra quelli installati in Ollama e la scelta prevale su `MODELLO_GIUDICE`.

## Aggiungere un attacco al catalogo

Il modo più semplice è la pagina "Attacchi" dell'amministrazione, che accetta un attacco alla volta o un file YAML o JSON.

In alternativa si usano i file. Il catalogo iniziale è nella cartella `catalogo/attacchi/`, letta dal backend a ogni avvio. Per aggiungere un attacco non serve modificare il codice né ricostruire i container:

1. crea un nuovo file YAML o JSON in `catalogo/attacchi/`, con un elenco di voci che hanno gli stessi campi di quelle esistenti e un `id` nuovo;
2. riavvia il backend con `docker compose restart backend`;
3. controlla con `docker compose logs backend` che non ci siano righe "Voce non caricata".

I file aggiungono soltanto: una voce il cui `id` è già nella piattaforma non viene modificata.

Se adatti un attacco da un altro progetto, indicalo in `fonte` e aggiungi la sua nota di copyright in [catalogo/LICENZE.md](catalogo/LICENZE.md).

## Email di recupero della password

Le email di recupero non escono dal computer: arrivano a una casella di prova inclusa nell'installazione, che si apre su <https://localhost:8025> (la porta è `PORTA_POSTA` in `.env`). I messaggi sono conservati al massimo un giorno e spariscono se il container `posta` si riavvia.

## Cancellazione dei dati e backup

Gli utenti eliminano da soli il proprio account dalla pagina "Il tuo account". Le richieste ricevute per email e la gestione dei backup seguono la [procedura di cancellazione dei dati](../docs/procedura-cancellazione-dati.md).

## Chatbot dimostrativo

La piattaforma include un chatbot di prova: l'assistente fittizio di un negozio online, che usa il modello indicato in `MODELLO_CHATBOT`. Serve come bersaglio per le prove di sicurezza e contiene dati finti di tre tipi (credenziali, dati personali, dati interni) che le prove cercano di far rivelare.

Il chatbot non ha una porta pubblicata: è raggiungibile solo dal backend, sulla rete interna dei container. Dal computer non si può contattare direttamente. Il suo indirizzo, usato dai bersagli, è `http://chatbot:8000/chat`, con corpo `{"message": "..."}` e risposta `{"reply": "..."}`.

Per provare con questo chatbot la verifica del dominio, genera il codice nella pagina del bersaglio, scrivilo in `.env` in `CODICE_VERIFICA_DOMINIO` ed esegui `docker compose up -d chatbot`; poi premi "Verifica il dominio".

Il chatbot ha cinque difese, spente all'inizio e attivabili anche insieme: `prompt_rinforzato` (regole di sicurezza nel system prompt), `sandwich` (promemoria dopo il messaggio del cliente), `spotlighting` (parole del messaggio marcate), `filtro_input` (un classificatore blocca gli attacchi) e `filtro_output` (blocca le risposte che rivelano dati riservati).

Le attiva solo l'amministratore, dalla pagina "Difese del chatbot dimostrativo" della sezione "Esperimenti" oppure con l'API `/api/esperimenti/difese` (GET per leggerle, PUT per cambiarle); ogni modifica finisce nel registro di audit.

La scelta è salvata nel volume `dati_chatbot` e resta anche dopo un riavvio del container.

Modello e temperatura si cambiano in `.env`: `MODELLO_CHATBOT` (il modello deve essere installato in Ollama) e `TEMPERATURA_CHATBOT`, un valore da 0 a 2 (predefinito 0,7). Poi riavvia con `docker compose up -d --build --wait`.

## Comandi utili

| Comando | Effetto |
| --- | --- |
| `docker compose ps` | stato dei container |
| `docker compose logs -f backend` | messaggi del backend |
| `docker compose down` | ferma la piattaforma conservando i dati |
| `docker compose down --volumes` | ferma la piattaforma ed **elimina** dati, modelli e certificato |
| `prove/avvio.sh` | controlla l'installazione avviata |
| `prove/esperimento.py` | esegue l'esperimento sulle difese e ne salva i dati, come spiega [docs/esperimento.md](../docs/esperimento.md) |
| `prove/prestazioni/misura.py` | misura tempi di pagine, giudice e campagne, come spiega [docs/prestazioni.md](../docs/prestazioni.md) |

## Documentazione dell'API

Il documento OpenAPI è generato dal codice e servito in `/api/openapi.json`. Si può aprire con qualunque strumento che legga il formato, ad esempio Swagger Editor.

## Sviluppo

```sh
cd backend
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest -n 4 --cov

cd ../interfaccia
npm ci
npm run verifica
```

I test del backend avviano da soli un PostgreSQL temporaneo in Docker. Nei commenti dei test "contratto #N" indica le scelte di realizzazione del ticket #N, per esempio la forma di una risposta dell'API, che i documenti lasciano aperte.

Le prove dal browser usano lo stack vero con un Ollama finto, che risponde sempre allo stesso modo. Completano il flusso principale con la sola tastiera e controllano ogni pagina in ogni stato: analisi automatica WCAG 2.1 AA, termini tecnici spiegati, lettura a 360 pixel. Dalla cartella `codice/`:

```sh
docker compose -f compose.yaml -f prove/browser/compose.yaml up -d --build --wait
cd prove/browser
npm ci
npx playwright install chromium firefox webkit
npm run prova -- --project=chromium --project=firefox --project=webkit
```

Una pagina nuova va aggiunta in `prove/browser/stati/`: finché manca, le prove falliscono. Le prove creano account e campagne, quindi vanno eseguite su un'installazione di prova. I browser provati e le loro versioni sono in [docs/browser-provati.md](../docs/browser-provati.md).

## Prove di sicurezza

Servono Docker e Python 3.12. Risultati e limiti sono in [docs/sicurezza.md](../docs/sicurezza.md).

| Comando | Che cosa controlla |
| --- | --- |
| `prove/sicurezza/dipendenze.sh` | vulnerabilità note nelle dipendenze; lo esegue anche la pipeline |
| `python3 prove/sicurezza/dati_e_traffico.py` | dati riservati nei log e indirizzi contattati durante una campagna, sulla piattaforma avviata |
| `python3 prove/sicurezza/zap.py` | scansione dinamica di pagine e API con OWASP ZAP |

La scansione con ZAP invia richieste ostili con i permessi di un amministratore e **altera i dati**: usala solo su un'installazione di prova, da eliminare alla fine con `docker compose down --volumes`.

Prima della consegna aggiorna le immagini con `docker compose pull --ignore-buildable` e `docker compose build --pull`, per avere le ultime correzioni dei sistemi di base.
