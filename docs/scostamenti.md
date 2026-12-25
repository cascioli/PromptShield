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
| #12 | UML, `Difesa.elaboraInput(m: String)` | L'operazione riceve e restituisce la richiesta al modello, cioè system prompt e messaggio insieme | Prompt rinforzato e spotlighting modificano il system prompt, che una sola stringa non può rappresentare |
| #12 | RF-DEM-02, filtro dell'output | Il blocco dei frammenti riguarda le parti riservate del system prompt e non il paragrafo delle informazioni pubbliche | Una risposta normale può ripetere alla lettera prezzi e tempi di reso: bloccarla renderebbe inutile il chatbot |
| #12 | RF-DEM-02, filtro dell'input | Il classificatore usa lo stesso modello del chatbot | Un terzo modello non starebbe in memoria insieme agli altri due nei 16 GB di riferimento |
| #12 | UML, `ChatbotDimostrativo.configura` | La configurazione attiva è salvata in un file del chatbot e resta dopo un riavvio | Un riavvio durante un esperimento toglierebbe le difese senza segnalarlo e falserebbe le misure |
| #18 | RF-TGT-08, UC-09 | Il codice va pubblicato all'indirizzo `/.well-known/promptshield.txt` del bersaglio; se cambia il dominio la verifica decade, se cambiano percorso o porta resta | Il requisito chiede un percorso noto senza dire quale; questo è il posto che il web riserva a questi file |
| #18 | RNF-SIC-06 | L'eccezione per il chatbot dimostrativo comprende anche la pagina del codice, sempre come URL completo | Senza, la verifica non si potrebbe provare nell'installazione locale |
| #17 | RF-ACC-03 | Una password nuova chiude tutte le sessioni aperte, ma non toglie il blocco per accessi falliti né la sospensione | I requisiti non legano il recupero al blocco (RNF-SIC-03) o alla sospensione (RF-ADM-01) |
| #17 | RF-ACC-04, RNF-SIC-03 | Per eliminare l'account serve la password, e una password errata conta come accesso fallito | Gli UML indicano la password come conferma; senza limite una sessione lasciata aperta permetterebbe di indovinarla |
| #17 | RF-ACC-04, RF-ADM-03 | Dopo l'eliminazione le voci di audit dell'utente restano senza autore e senza dettagli | I dettagli contengono nomi e URL dei bersagli; azione e istante bastano al registro |
| #17 | RF-ACC-04 | L'unico amministratore attivo non può eliminare il proprio account | Nessuno potrebbe più gestire la piattaforma |
| #17 | RNF-RIS-03 | Un comando per chi gestisce l'installazione cancella un account su richiesta | Un utente sospeso non può accedere e quindi non può eliminarsi da solo |
| #17 | RNF-RIS-02 | I giorni di conservazione si contano dalla fine della campagna, o dall'avvio se manca la fine | Il requisito non indica da quando si contano |
