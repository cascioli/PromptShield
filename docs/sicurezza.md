# Verifiche di sicurezza prima della consegna

Controlli del ticket #21 sulla piattaforma completa avviata con Docker Compose. I comandi per ripeterli sono in [codice/README.md](../codice/README.md), sezione "Prove di sicurezza".

| Requisito | Strumento | Esito del 26/12/2026 |
| --- | --- | --- |
| RNF-SIC-09, scansione dinamica | OWASP ZAP 2.17.1 | nessun rischio alto o medio |
| RNF-SIC-09, dipendenze | Trivy 0.77.0 | nessuna vulnerabilità alta o critica |
| RNF-SIC-08, log | ricerca di valori di prova | nessun valore trovato |
| RNF-RIS-01, traffico in uscita | tcpdump e tshark | nessun indirizzo esterno |

## Scansione dinamica

La scansione attiva è fatta due volte, con la sessione di un utente e con quella di un amministratore. ZAP conosce tutte le operazioni dal documento OpenAPI e parte da richieste con identificativi veri: bersaglio, campagne, report, confronto, esperimento e campione. Lo script controlla che tutte le letture di partenza riescano, 12 per l'utente e 19 per l'amministratore, altrimenti si ferma. La prima fase invia richieste alterate; la seconda apre le pagine in un browser e ne preme i pulsanti. Alla fine della prima fase i dati di partenza c'erano ancora, e la sessione è rimasta valida fino in fondo.

| Rischio | Avvisi | Valutazione |
| --- | --- | --- |
| Alto, medio | nessuno | |
| Basso | Testo HTML restituito in una risposta JSON (`/api/bersagli`, `/api/amministrazione/audit`) | Sono i testi scritti dalla scansione. ZAP dà affidabilità bassa all'avviso perché la risposta non è HTML; la prova con il browser non ha trovato script eseguiti |
| Basso | Possibile data e ora in un numero (dettaglio di un esperimento) | L'unico numero di dieci cifre in quella risposta è il seme casuale dell'esperimento, che ZAP scambia per una data |
| Informativo | Moduli di accesso, cookie di sessione, cache, email come parametro della ricerca utenti | Descrivono il funzionamento, non un difetto |

Una scansione precedente aveva trovato un difetto vero: sospendere e riattivare lo stesso utente nello stesso momento bloccava le due operazioni nella base dati e una finiva con un errore interno. È corretto e coperto da un test. Nella scansione finale il backend non ha registrato errori imprevisti.

La prima esecuzione, inoltre, chiedeva l'elenco delle campagne con un filtro sbagliato e confrontava una campagna con se stessa: la piattaforma rifiutava le due richieste, quindi storico e confronto non erano provati come utente. Lo script è corretto e la scansione è stata ripetuta sul codice finale per entrambi i ruoli, con il finto Ollama delle prove dal browser: i risultati qui sopra sono i nuovi.

La scansione non copre l'uscita dall'account, esclusa perché chiuderebbe la sessione in uso. Uno strumento automatico inoltre non sa se un utente può leggere i dati di un altro: questo lo controllano i test del backend (RNF-SIC-04).

## Dipendenze

Si controllano le versioni bloccate in `uv.lock` e nei `package-lock.json`, comprese quelle usate solo per lo sviluppo. Il controllo gira anche nella pipeline. Come controprova, con una versione vecchia di Starlette nel file il comando segnala tre vulnerabilità alte e fallisce.

Resta una vulnerabilità di livello medio: CVE-2026-137940 in Pillow 13.0.0, per ora senza una versione corretta. Riguarda la divisione di `ImageMath`. Pillow è installato da fpdf2, che crea i PDF, e la piattaforma non usa `ImageMath`.

Il controllo è stato ripetuto il 30/12/2026, prima della consegna, con l'archivio di Trivy di quel giorno: ancora nessuna vulnerabilità alta o critica, e la stessa di livello medio in Pillow, sempre senza correzione.

### Immagini di base dei container

Il gruppo applica il limite di RNF-SIC-09 alle librerie dichiarate dal progetto e non alle immagini di base, che fanno comunque parte dell'installazione. Trivy vi trova vulnerabilità alte o critiche che il gruppo può correggere solo in parte.

| Immagine | Alte o critiche | Che cosa si è fatto o perché restano |
| --- | --- | --- |
| Backend e chatbot, `python:3.12-slim-trixie` | 53 alte nei pacchetti Debian, nessuna con una correzione disponibile | Ricostruire con `--pull` installa le correzioni quando escono |
| Caddy, `caddy:2.11-alpine` | 0 nei pacchetti Alpine; 9 alte nel programma `caddy` | L'immagine installa gli aggiornamenti di Alpine. Le altre dipendono dalle librerie con cui Caddy è compilato: serve una nuova versione di Caddy |
| `postgres:17-alpine` | 3 alte in `busybox`; 29 alte e 1 critica in `gosu` | `gosu` serve solo a cambiare utente all'avvio e non riceve dati dalla rete. Il container è su una rete interna senza accesso a Internet |
| `axllent/mailpit:v1.35.1` | 3 alte in `busybox` | La casella di prova non usa quei comandi |

Anche questo controllo è stato ripetuto il 30/12/2026, dopo avere scaricato di nuovo le immagini di base e ricostruito senza cache quelle di backend e Caddy: i numeri sono gli stessi della tabella.

Tutte le porte pubblicate rispondono solo da questo computer.

## Dati riservati nei log

Lo script usa la piattaforma con valori riconoscibili e poi li cerca nei log di tutti i container, com'erano e nelle codifiche URL, JSON e base64. Copre registrazione, accesso riuscito e fallito, richieste malformate, recupero della password, bersaglio con intestazione, system prompt e canary, una campagna conclusa e una sospesa per errori, eliminazione dell'account.

I valori cercati sono quattordici: tre password dell'utente, quella dell'amministratore e quella della base dati, tre cookie di sessione, token di recupero, intestazione del bersaglio, due canary, system prompt, chiave di cifratura. Nessuno compare nelle 2.113 righe di log dei sei container. Come controprova, un valore scritto apposta nel log del backend è stato trovato.

## Traffico in uscita

Durante lo stesso percorso lo script registra i pacchetti nello spazio di rete di ogni container. La campagna conclusa ha 30 tentativi, quella sospesa 11. La prova è stata fatta con Ollama in container e ripetuta con Ollama installato sul computer.

| Container | Con chi comunica |
| --- | --- |
| Caddy | questo computer, backend, casella di prova |
| Backend | Caddy, base dati, chatbot, Ollama, casella di prova |
| Chatbot | backend, Ollama |
| Base dati, casella di prova, Ollama | solo con i container che li usano |

Nessun pacchetto è andato a indirizzi esterni. Come controprova, una connessione del backend a un sito esterno, fatta prima della campagna, è stata riconosciuta.

La prova ha portato a due correzioni:

- a ogni avvio Ollama chiedeva al proprio sito se i modelli erano aggiornati e lasciava aperta la connessione, senza dati, per alcuni minuti. Ora scarica un modello solo se manca;
- Ollama elenca tra i modelli anche quelli "cloud", che esegue sui propri server. Sceglierne uno come giudice avrebbe inviato fuori messaggi e risposte. Ora la piattaforma non li propone, li rifiuta e li segnala come mancanti; nel container sono disattivati.

Con la revisione finale è stato chiuso anche l'ultimo caso: un modello "cloud" scritto apposta in `.env`. Prima di usare un modello la piattaforma e il chatbot dimostrativo chiedono a Ollama l'elenco e rifiutano quelli che non girano sul computer; se l'elenco non arriva non inviano nulla. Lo provano i test del backend, con un Ollama finto. La misura del traffico riguarda i container e non i programmi del computer: con Ollama installato sul computer resta consigliato `OLLAMA_NO_CLOUD=1`, come spiega il README.
