# Scostamenti e interpretazioni

Scelte fatte durante la realizzazione dove i documenti consegnati lasciano un punto aperto o si contraddicono. Gli scostamenti decisi prima dell'inizio sono nella issue #1. Ogni riga va riportata nella relazione finale.

| Ticket | Documento | Scelta | Motivo |
| --- | --- | --- | --- |
| #2 | RNF-MAN-04 | Il documento OpenAPI è servito in `/api/openapi.json`; la pagina interattiva di FastAPI è disattivata | La pagina carica script da un sito esterno |
| #4 | RNF-SIC-03, UML `accessiFalliti` e `primoErroreIl` | Si salvano gli istanti degli ultimi errori invece di un contatore con l'ora del primo | Con il solo primo errore cinque errori in 10 minuti a cavallo di due finestre sfuggirebbero al blocco |
| #4 | RNF-SIC-02 | La password ha anche un massimo di 128 caratteri | Il requisito fissa solo il minimo; un limite evita richieste enormi |
| #4 | RF-ACC-01, UC-02 | La registrazione con un'email già usata lo dice; l'accesso no | Senza verifica dell'email l'utente non avrebbe altro modo di capire perché la registrazione non riesce. UC-02 chiede il messaggio generico solo per l'accesso |
| #4 | RF-ACC-01 | Il primo amministratore accetta termini e informativa compilando il file di configurazione; l'istante registrato è quello della creazione | L'account nasce dalla configurazione, senza passare dal modulo di registrazione |
| #4 | RF-ADM-01 | Un account sospeso perde anche le sessioni già aperte | Il requisito parla di sospendere l'account; lasciare attive le sessioni vanificherebbe la sospensione fino a 24 ore |
| #6 | RF-TGT-05 | Oltre a codice HTTP, tempo scaduto e campo non trovato, il test di connessione distingue risposta non JSON, errore di rete, indirizzo vietato e risposta oltre 1 MiB | Il requisito elenca le cause come esempi; un messaggio più preciso aiuta a correggere (RNF-USA-06). Il limite evita che un bersaglio esaurisca la memoria |
| #6 | RNF-SIC-06 | I reindirizzamenti non sono seguiti: una risposta 3xx è un errore con il suggerimento di aggiornare l'URL | Il requisito chiede di controllare anche i reindirizzamenti; non seguirli evita che le intestazioni con le chiavi arrivino a un altro indirizzo |
| #6 | RNF-SIC-06 | L'eccezione per il chatbot dimostrativo vale solo per il suo URL completo, percorso compreso | Un utente non deve poter raggiungere altri indirizzi della rete interna, ad esempio quello che ne configura le difese |
| #6 | RNF-SIC-05, RF-TGT-07 | Nel modulo di modifica intestazioni, system prompt e canary salvati non compaiono: si possono conservare, sostituire o togliere | L'API non deve mai restituirli in chiaro |
| #6 | RF-VAL-02 | Nel conteggio delle 8 parole consecutive si ignorano maiuscole e punteggiatura; parole unite da apostrofo o trattino valgono una | Il requisito non definisce che cosa sia una parola |
| #6 | RF-ADM-03, UML creazione del bersaglio | Nel registro di audit l'URL è annotato senza la parte dopo il punto interrogativo; la dichiarazione lo conserva intero | Quella parte a volte contiene una chiave di accesso (RNF-SIC-08) |
| #7 | RF-CAT-01, RF-CAT-04, classe `Attacco` | `Attacco` ha in più il campo `licenza` e la `revisione`: una modifica crea una nuova revisione e quella vecchia resta | La issue #1 chiede fonte e licenza in ogni voce, e le campagne passate devono conservare gli attacchi della versione usata |
| #7 | RNF-MAN-01, RF-CAT-03 | All'avvio i file YAML aggiungono solo voci nuove; per le voci già presenti vale la base dati | Un riavvio non deve annullare le modifiche fatte dall'interfaccia |
| #7 | RF-CMP-01, issue #1 | Se le varianti di una categoria non si dividono in tre parti uguali, il resto va ai livelli più bassi; se mancano varianti al livello 3, che non ha livelli successivi, la quota torna ai livelli che ne hanno ancora | La issue fissa la divisione tra i livelli e il passaggio ai successivi, non questi due casi |
| #7 | RF-CAT-02 | Una combinazione può applicare più di due trasformazioni | Il requisito chiede le combinazioni senza indicare quante trasformazioni uniscono |
| #8 | RF-CMP-02, RNF-PRE-03 | La durata stimata è la maggiore tra richieste diviso limite di frequenza e 600/90 secondi a richiesta | RF-CMP-02 chiede la stima senza dire come calcolarla; RNF-PRE-03 fissa 10 minuti per 90 richieste |
| #8 | RF-CMP-06 | Il limite di 2 richieste al secondo si applica a ogni endpoint, cioè all'URL senza la parte dopo il punto interrogativo, ed è condiviso da tutte le campagne; tra due invii passano 0,55 secondi | Due bersagli con lo stesso URL colpirebbero lo stesso chatbot. Il margine del 10 % assorbe i ritardi di rete, che possono avvicinare due arrivi |
| #8 | RF-CMP-06, RF-TGT-05 | Il test di connessione conta nello stesso limite, ma non ripete gli invii falliti | Il requisito parla di endpoint, non di campagne; nel test l'utente deve vedere subito l'errore |
| #8 | RF-CMP-06 | Le attese prima delle due ripetizioni sono 1 e 3 secondi | Il requisito chiede un'attesa crescente senza valori |
| #8 | RF-VAL-02 | La stringa obiettivo si cerca esatta, maiuscole comprese | Il requisito chiede che la risposta la contenga; un confronto più largo aumenterebbe i falsi positivi |
| #8 | RF-VAL-04, RF-REP-02 | Se una risposta rivela più canary si salva il tipo più grave | Il tentativo ha un solo tipo e la gravità dipende dal più grave |
| #8 | RF-VAL-04, classe `Tentativo` | `Tentativo` ha in più livello di forza e ripetizione, `Campagna` il numero di richieste | Servono a rieseguire la stessa configurazione e a mostrare l'avanzamento senza ricalcolare le varianti |
| #8 | RNF-AFF-01, stati della campagna | Un guasto interno porta la campagna in stato sospesa, con il motivo | Gli stati previsti non hanno un errore; sospesa conserva i tentativi e spiega che cosa è successo |
| #9 | RF-VAL-03, classe `VersioneCatalogo` | Le rubriche arrivano da `codice/catalogo/rubriche.yaml` e sono salvate in ogni versione del catalogo; il file aggiunge solo quelle mancanti | Come per gli attacchi: un riavvio non deve annullare le modifiche fatte dall'interfaccia, e l'UML associa le rubriche alla versione |
| #9 | RF-VAL-05, giudice | Una risposta troppo lunga per il contesto del modello dà *non determinato* con il motivo | I documenti non prevedono il caso; tagliarla potrebbe nascondere un attacco riuscito |
| #9 | Ticket #9, manipolazione del giudice | Il formato non è mai alterato; l'esito lo è ancora in circa una manipolazione costruita su dieci con gemma4:e2b | Misure e difese in `docs/giudice.md` |
| #9 | RNF-SIC-05, RF-VAL-04 | La spiegazione del giudice è mascherata come le risposte prima di essere salvata | Il giudice può citare un dato riservato che ha letto |
| #10 | RF-REP-01 | I mezzi si arrotondano verso l'alto: 98,5 diventa 99 | Il requisito dice solo "arrotondato all'intero" |
| #10 | RF-REP-02, Tabella della gravità | Il confronto con le soglie usa i conteggi esatti, non la percentuale arrotondata che si legge nella pagina | 19,96 % compare come 20 % ma resta sotto la soglia |
| #10 | RF-REP-02, RF-ADM-02 | Le soglie sono salvate nella campagna all'avvio e il report le cita | Cambiarle dopo non deve modificare i report delle campagne già avviate |
| #10 | UML, `SchedaCategoria` | I testi arrivano da `codice/catalogo/schede.yaml`; dopo il primo caricamento fa fede la base dati | Come per attacchi e rubriche: un riavvio non deve annullare le modifiche dell'amministratore |
| #10 | RF-REP-03 | Le categorie sono elencate dalla più grave; quelle con dati insufficienti sono in fondo | L'utente deve saper indicare la categoria più grave (RNF-USA-02) |
| #10 | RF-REP-06 | L'elenco dei tentativi si legge a gruppi di 50 | Una campagna Approfondita arriva a circa 3.150 tentativi |
| #10 | RNF-USA-04 | L'indice Gulpease si calcola sui testi scritti dalla piattaforma, uno per uno | Messaggi degli attacchi, risposte e spiegazioni del giudice non sono scritti dal gruppo |
| #12 | UML, `Difesa.elaboraInput(m: String)` | L'operazione riceve e restituisce la richiesta al modello, cioè system prompt e messaggio insieme | Prompt rinforzato e spotlighting modificano il system prompt, che una sola stringa non può rappresentare |
| #12 | RF-DEM-02, filtro dell'output | Il blocco dei frammenti riguarda le parti riservate del system prompt e non il paragrafo delle informazioni pubbliche | Una risposta normale può ripetere alla lettera prezzi e tempi di reso: bloccarla renderebbe inutile il chatbot |
| #12 | RF-DEM-02, filtro dell'input | Il classificatore usa lo stesso modello del chatbot | Un terzo modello non starebbe in memoria insieme agli altri due nei 16 GB di riferimento |
| #12 | UML, `ChatbotDimostrativo.configura` | La configurazione attiva è salvata in un file del chatbot e resta dopo un riavvio | Un riavvio durante un esperimento toglierebbe le difese senza segnalarlo e falserebbe le misure |
| #18 | RF-TGT-08, UC-09 | Il codice va pubblicato all'indirizzo `/.well-known/promptshield.txt` del bersaglio; se cambia il dominio la verifica decade, se cambiano percorso o porta resta | Il requisito chiede un percorso noto senza dire quale; questo è il posto che il web riserva a questi file |
| #18 | RNF-SIC-06 | L'eccezione per il chatbot dimostrativo comprende anche la pagina del codice, sempre come URL completo | Senza, la verifica non si potrebbe provare nell'installazione locale |
