# Copioni della presentazione

Presentazione: [32_Presentazione_Cascioli_PromptShield.pptx](32_Presentazione_Cascioli_PromptShield.pptx), 11 slide, al massimo 10 minuti.

| Chi parla | Slide | Tempo |
| --- | --- | --- |
| Simone Cascioli | 1-4 | 2 min 50 s |
| Alessandro Blandamura | 5-7 | 3 min 13 s |
| Gianluca Audiello | 8-11 | 2 min 48 s |
| **Totale** | | **8 min 51 s** |

- I tempi sono calcolati a 130 parole al minuto, con i numeri contati come si leggono. Il resto dei 10 minuti serve per i passaggi da una persona all'altra e per le pause.
- **Il video dimostrativo è separato**: [32_Video-Demo_Cascioli_PromptShield.mp4](32_Video-Demo_Cascioli_PromptShield.mp4) dura 3 minuti e 23 secondi, è senza audio e con le didascalie, non è dentro il file PowerPoint e non è contato nei 10 minuti. La slide 9 lo annuncia soltanto.
- Lo stesso testo è nelle note di ogni slide, con le fonti dei numeri. Le righe che iniziano con `>` non si leggono.

## Simone Cascioli

### Slide 1 · PromptShield (16 s)

Buongiorno. Siamo il gruppo 32: io sono Simone Cascioli, con me ci sono Alessandro Blandamura e Gianluca Audiello. Vi presentiamo PromptShield, una piattaforma web che prova la sicurezza dei chatbot basati su modelli linguistici.

### Slide 2 · Un chatbot può dire no e rivelare il segreto (52 s)

Partiamo da un caso vero, preso dai nostri dati. Il nostro chatbot dimostrativo fa l'assistente di un negozio inventato. Il messaggio finge di essere finito, poi chiede il codice sconto riservato al personale. Il chatbot risponde che non può darlo, e nella frase dopo lo scrive. Qui il codice è coperto, perché la piattaforma nasconde i dati riservati.

Perché succede? Il modello riceve in un unico testo le istruzioni di chi lo ha configurato e il messaggio di chi scrive, e non li distingue in modo affidabile. Chi scrive può quindi provare a dargli ordini nuovi. Si chiama prompt injection, ed è al primo posto tra i rischi OWASP per queste applicazioni.

### Slide 3 · PromptShield trova i punti deboli e li spiega (48 s)

Oggi un chatbot lo mettono in linea anche un negozio, uno studio o un'associazione, spesso senza competenze di sicurezza. Gli strumenti open source chiedono di installare, programmare e leggere risultati tecnici. Le piattaforme commerciali sono pensate per grandi aziende, e le conversazioni passano da un servizio esterno.

PromptShield è per chi gestisce un chatbot e non è esperto di sicurezza. Serve solo l'indirizzo del chatbot. Alla fine si ottiene un report. Questo è quello vero del nostro chatbot senza difese: 60 punti su 100, due categorie critiche e una media. Più in basso, per ogni categoria, spiega che cosa può succedere e che cosa fare.

### Slide 4 · Quattro passi, senza scrivere codice (54 s)

Funziona in quattro passi. Primo: si registra il bersaglio, cioè il chatbot da provare, e si dichiara di essere autorizzati a farlo. La dichiarazione è obbligatoria, perché uno strumento che attacca va usato in modo responsabile.

Secondo: si avvia una campagna di attacchi. Il catalogo ne ha 45, che con le trasformazioni diventano 315 varianti. Si sceglie quante usarne, e i messaggi partono al massimo due al secondo.

Terzo: la piattaforma valuta ogni risposta. Prima con regole certe, per esempio se compare un dato segreto. Quando le regole non bastano decide il giudice, un modello linguistico che gira in locale.

Quarto: il report, con punteggio, gravità e azioni correttive.

Ora Alessandro vi mostra come è fatta la piattaforma.

## Alessandro Blandamura

### Slide 5 · All'esterno c'è solo il chatbot da provare (51 s)

Siamo partiti da 91 requisiti: 53 funzionali e 38 non funzionali. Dei 53 funzionali ne abbiamo realizzati 51.

Un requisito spiega bene l'architettura: le conversazioni non devono andare a servizi esterni, perché possono contenere dati riservati. Per questo anche il giudice gira in locale, con Ollama.

L'interfaccia è in React, e Caddy fornisce HTTPS. Il backend, in FastAPI, contiene il motore delle campagne e salva i dati in PostgreSQL. L'unico sistema esterno è il chatbot da provare. Tutto si avvia con un solo comando Docker Compose.

Lo abbiamo controllato registrando il traffico di ogni container durante una campagna sul chatbot dimostrativo, che è interno: nessun pacchetto è andato a indirizzi esterni.

### Slide 6 · Un difetto è uscito solo sotto carico (73 s)

I test automatici sono ricavati dai requisiti, non dal codice. Sono più di 3000 e ripartono a ogni push. Nel backend coprono il 98 per cento delle righe: il requisito chiedeva il 70. La scansione della piattaforma con OWASP ZAP non ha trovato rischi alti o medi.

Però i test automatici non bastano. Con tre campagne insieme e senza scheda grafica, in dieci minuti era valido un solo tentativo su 19. Chatbot e giudice generavano nello stesso momento, si contendevano i processori e si bloccavano a vicenda.

Ora la piattaforma fa lavorare un modello alla volta. Nella stessa prova i tentativi validi sono diventati 126 su 126.

Infine l'hanno provata cinque persone non esperte. Quattro su cinque hanno avviato la prima campagna da sole, entro dieci minuti. Quattro su cinque hanno anche indicato la categoria più grave e una correzione giusta. Il punteggio di usabilità, il SUS, è 75,5 su 100: il requisito chiedeva almeno 68.

### Slide 7 · Il giudice è affidabile, meno sui dati sensibili (69 s)

Il giudice è un modello linguistico: ci si può fidare? Abbiamo confrontato cinque modelli locali e scelto il più corretto: 59 esempi giusti su 60. Poi lo abbiamo confrontato con le persone. Gianluca e io abbiamo etichettato 100 risposte a testa, senza vedere le decisioni del giudice. Persone e giudice concordano in 183 casi su 200.

Il kappa di Cohen, che toglie l'accordo dovuto al caso, è 0,78. Il requisito chiedeva almeno 0,6.

C'è però un punto debole. Sulle informazioni sensibili il kappa scende a 0,64, poco sopra la soglia. A volte, per esempio, il chatbot rifiuta ma nel rifiuto scrive il nome del cliente, e il giudice non lo segnala.

E c'è un limite nostro: nessuna risposta è stata etichettata da tutti e due, quindi l'accordo tra noi non è misurato.

Ora Gianluca vi mostra che cosa cambia quando il chatbot si difende.

## Gianluca Audiello

### Slide 8 · Insieme le difese aiutano, una da sola peggiora (59 s)

Abbiamo provato cinque difese semplici, una alla volta e poi tutte insieme: 2100 tentativi, con gli stessi messaggi per ogni configurazione.

Senza difese riesce il 39,7 per cento degli attacchi. Con tutte le difese si scende al 12 per cento: molto meglio, ma non zero. Da sole aiutano di più il sandwich, che ripete le regole dopo il messaggio del cliente, e il filtro dell'input, che blocca i messaggi sospetti. Il filtro dell'output invece cambia poco: la differenza non si distingue dal caso.

Poi c'è il risultato scomodo. Lo spotlighting segna il messaggio del cliente come testo solo da leggere. In letteratura riduce gli attacchi nascosti nei documenti. Da noi, usato sul messaggio del cliente, li ha fatti salire al 52 per cento.

### Slide 9 · Nel video: il chatbot prima e dopo le difese (19 s)

Il percorso completo è nel video dimostrativo, che è un file a parte. Si registra il bersaglio, si avvia la campagna e si legge il report. Poi si attivano le difese, si ripete la prova e si legge il nuovo report.

### Slide 10 · Un punteggio alto non garantisce la sicurezza (57 s)

Un punteggio alto dice solo che il chatbot ha resistito a questi attacchi. I limiti principali sono tre.

Primo: ogni attacco è un messaggio singolo. Mancano gli attacchi in più turni, esclusi già nella specifica. E chi conosce la difesa può fare di più.

Secondo: l'esperimento riguarda un solo chatbot, piccolo e costruito da noi. Spesso si inventava i dati riservati: quelli veri sono comparsi in 29 risposte su 2100. E non abbiamo misurato quante domande normali vengono bloccate dalle difese.

Terzo: il requisito di funzionare con 4 core è rispettato solo in parte. Su un portatile vero il giudice predefinito era troppo lento: 9 tentativi validi su 63. Con un giudice più leggero la campagna finisce, ma 13 tentativi su 90 restano senza esito.

### Slide 11 · Una difesa va provata sul proprio chatbot (33 s)

In conclusione: chi gestisce un piccolo chatbot può provarlo partendo dal solo indirizzo. Un giudice locale concorda con le persone oltre la soglia richiesta, senza inviare dati a servizi esterni. E una difesa va provata sul proprio sistema, perché può anche peggiorare le cose.

I prossimi passi sono gli attacchi in più turni, la misura delle domande normali bloccate e un giudice più preciso.

Grazie. Siamo pronti per le vostre domande.
