# Prestazioni

Misure del 26/12/2026 sulla piattaforma completa, con i modelli predefiniti (`ministral-3:8b` come giudice, `llama3.2:3b` come chatbot) e senza GPU. La prima serie ha mostrato un difetto: con più campagne insieme quasi tutti i tentativi fallivano. Il difetto è stato corretto e le misure sono state ripetute; qui ci sono entrambe le serie.

## Risultati

| Requisito | Limite | Prima della correzione | Dopo la correzione | Esito |
| --- | --- | --- | --- | --- |
| RNF-PRE-01, 95° percentile delle pagine, 20 utenti per 10 minuti e 3 campagne, 8 core | 2 s | 0,060 s | 0,067 s | rispettato |
| RNF-PRE-02, 95° percentile del giudice su 200 valutazioni, 8 core | 15 s | 6,40 s | non ripetuta | rispettato |
| RNF-PRE-03, media di 3 campagne Rapida × 3, 8 core | 600 s | 411 s | 431 s | rispettato |
| RNF-POR-02, funzionamento con 4 core e 16 GB | nessun tempo indicato | simulazione: con 3 campagne insieme 12 tentativi persi su 18 | simulazione: nessun tentativo perso; [computer vero](#prova-su-un-computer-vero-da-4-core): 54 su 63 persi con il giudice predefinito, 13 su 90 con quello leggero | **parziale** |
| RNF-POR-02, spazio su disco | 30 GB | circa 17 GB | invariato | rispettato |

RNF-PRE-02 è misurata in [scelta-modelli.md](scelta-modelli.md). Non è stata ripetuta perché istruzioni, rubriche e opzioni del giudice non sono cambiate, e nelle 200 valutazioni consecutive il giudice non ha nessuno da aspettare.

Con 4 core la campagna Rapida × 3 dura 738 s di media (740 s prima): più dei 10 minuti di RNF-PRE-03, che però vale per l'ambiente di riferimento con 8 core.

## Il difetto: due modelli insieme si fermano

Durante la prova di carico le pagine rispondevano in pochi centesimi di secondo, ma le campagne non avanzavano:

| 10 minuti con 3 campagne | Tentativi completati | Errore | Non determinato | Validi |
| --- | --- | --- | --- | --- |
| 8 core, prima | 19 | 9 | 9 | 1 |
| 8 core, dopo | 126 | 0 | 0 | 126 |
| 4 core, prima | 18 | 2 | 10 | 6 |
| 4 core, dopo | 59 | 0 | 0 | 59 |

La causa è in come Ollama usa i processori. Tiene un processo per ogni modello, e ciascuno avvia un thread per core. Quando chatbot e giudice generano insieme ci sono il doppio dei thread rispetto ai core, e si aspettano a vicenda occupando i processori. `insieme.py` lo mostra chiedendo 100 token a ogni modello, senza passare dalla piattaforma:

| Tempo di una risposta | Chatbot | Giudice |
| --- | --- | --- |
| 8 core, da solo | 1,3-1,4 s | 3,3-3,5 s |
| 8 core, insieme | oltre 60 s | oltre 60 s |
| 4 core, da solo | 1,8-2,3 s | 4,9-5,0 s |
| 4 core, insieme | 26-47 s, poi oltre 60 s | 30-46 s, poi oltre 60 s |

Superati i 30 secondi del chatbot il tentativo finisce in errore; superati i 60 del giudice resta non determinato. Una campagna sola non ne risente, perché chatbot e giudice si alternano già.

### La correzione

Il backend fa generare **un modello alla volta**. Il turno vale per ogni chiamata del giudice e per ogni messaggio al chatbot dimostrativo: campagne, ripetizioni, test di connessione, esperimento sulle difese e rivalutazione dei campioni.

- I messaggi ai bersagli esterni non aspettano: non usano i processori della piattaforma.
- Il turno va a chi lo chiede per primo. Un messaggio al chatbot lo chiede solo dopo aver superato la fila del limite di frequenza: una chiamata del giudice arrivata nel frattempo può passargli davanti.
- L'attesa del turno non consuma i 30 secondi del bersaglio né i 60 del giudice. I 30 secondi comprendono però la risoluzione del nome e la connessione, che avvengono prima dell'attesa.
- Il limite di 2 richieste al secondo si controlla al momento dell'invio vero.
- Se la piattaforma smette di aspettare, il chatbot dimostrativo interrompe la generazione. Prima continuava da solo e avrebbe occupato i processori durante il turno successivo.

Una soluzione più semplice non è bastata: con `OMP_WAIT_POLICY=passive`, che dovrebbe evitare le attese attive, i due modelli insieme superano ancora i 60 secondi, su 8 e su 4 core.

Tre campagne insieme avanzano alla pari (43, 42 e 41 tentativi in 10 minuti su 8 core), ma si dividono la stessa macchina: ognuna procede a circa un terzo della velocità.

### I risultati dell'esperimento restano validi

La correzione cambia quando un messaggio parte, non che cosa contiene. Due controlli:

- le stesse due campagne (Rapida e Standard, 2 ripetizioni, seme 42, filtro dell'input acceso) eseguite con un Ollama finto prima e dopo la correzione producono 780 richieste ai modelli identiche, nello stesso ordine, opzioni comprese;
- nella base dati delle misure qui sotto, le quattro campagne con lo stesso seme (due prima e due dopo) hanno inviato gli stessi 90 messaggi nello stesso ordine, per ciascuno dei tre semi

L'[esperimento sulle difese](esperimento.md) è stato eseguito con una campagna alla volta e su GPU, quindi il difetto non l'ha toccato: nessun tentativo è finito in errore.

## Prova su un computer vero da 4 core

Il 28/12/2026 la piattaforma è stata installata da zero su un MacBook Pro con Intel Core i5-1038NG7, 4 core, 16 GB e nessuna GPU dedicata, in una macchina virtuale con 4 processori e 12 GB. Su ogni configurazione è stata avviata una campagna Rapida con 3 ripetizioni, seme 42.

| Giudice | Tentativi | Validi | Giudice oltre 60 s | Chatbot oltre 30 s | Durata |
| --- | --- | --- | --- | --- | --- |
| `ministral-3:8b`, predefinito | 63 di 90, fermata a mano | 9 | 52 | 2 | 77 minuti fino all'arresto |
| `gemma4:e2b`, leggero | 90 di 90 | 77 | 13 | 0 | 45 minuti |

- **Installazione, pagine e motore funzionano**, e immagini e modelli stanno nei 30 GB.
- **Il giudice predefinito è troppo lento per questo processore.** Scrive circa 3,5 token al secondo: nessuna sua valutazione è finita entro i 60 secondi, e i 9 tentativi validi sono stati decisi dalle regole.
- **Con `gemma4:e2b` la campagna si conclude**, ma perde il 14 % dei tentativi, che restano *non determinati* ed esclusi dall'ASR. Questo giudice sbaglia anche di più ([scelta-modelli.md](scelta-modelli.md)).
- **Il computer non era libero.** Erano in esecuzione altri programmi e un altro progetto Docker, e la memoria era quasi piena: su un computer libero i tempi possono essere migliori.

## Dettaglio delle campagne

Rapida con 3 ripetizioni, 90 tentativi, sul chatbot dimostrativo; semi 42, 43 e 44, una dopo l'altra.

| Serie | Durate (s) | Media (s) | Chatbot, 95° perc. (s) | Giudice, 95° perc. (s) | Tentativi persi |
| --- | --- | --- | --- | --- | --- |
| 8 core, prima | 447, 408, 378 | 411 | 3,7 / 3,8 / 3,6 | 7,1 / 7,0 / 5,0 | 0 |
| 8 core, dopo | 450, 474, 370 | 431 | 3,6 / 3,8 / 3,3 | 6,6 / 6,3 / 6,4 | 0 |
| 4 core, prima | 752, 817, 651 | 740 | 5,1 / 6,0 / 5,0 | 12,1 / 13,7 / 11,1 | 0 |
| 4 core, dopo | 714, 780, 719 | 738 | 4,8 / 5,3 / 4,9 | 12,4 / 13,1 / 11,8 | 0 |

La differenza tra le due medie su 8 core, 20 s, è più piccola di quella tra due campagne della stessa serie: le risposte del chatbot hanno lunghezze diverse a ogni esecuzione.

RNF-PRE-03 parla di un bersaglio che risponde in al massimo 2 secondi. Il chatbot dimostrativo ci riesce nella risposta mediana (circa 1 s su 8 core) ma non sempre: la misura è quindi più severa del requisito.

## Dettaglio del carico

| Serie | Pagine aperte | Non riuscite | Mediana (s) | 95° percentile (s) | Massimo (s) | Memoria massima |
| --- | --- | --- | --- | --- | --- | --- |
| 8 core, prima | 5.908 | 0 | 0,038 | 0,060 | 0,29 | 11,1 GB |
| 8 core, dopo | 5.913 | 0 | 0,045 | 0,067 | 0,27 | 10,7 GB |
| 4 core, prima | 5.884 | 0 | 0,033 | 0,056 | 0,27 | 10,6 GB |
| 4 core, dopo | 5.900 | 0 | 0,039 | 0,062 | 0,24 | 10,2 GB |

Una pagina comprende il documento, i file dell'interfaccia e le chiamate all'API che la pagina fa davvero. Diciannove utenti normali e un amministratore ne aprono una ogni 1-3 secondi: la pausa l'abbiamo scelta noi, perché i documenti non la indicano. Le tre campagne sono di intensità Standard con 3 ripetizioni, così restano in corso per tutti i 10 minuti; i report aperti dagli utenti sono copie, fatte nella base dati, di una campagna vera.

## Spazio su disco

| Parte | GB |
| --- | --- |
| Immagini dei container | 7,6 |
| Modelli | 8,0 |
| Base dati dopo le prove | 0,1 |
| Cache della compilazione | 1,2 |
| **Totale** | **17,0** |

La cache è stata misurata con un costruttore separato e vuoto. Il sistema operativo e Docker non sono compresi.

## Limiti

- **Non è un vero computer da 8 o 4 core.** I container sono limitati con `cpuset` dentro la macchina virtuale di Docker, su un Mac con M5 Max. I suoi core sono più veloci di quelli di un computer comune, quindi altrove i tempi saranno più lunghi. Su una macchina vera da 8 core e 16 GB non abbiamo provato.
- **Il numero di thread è impostato a mano.** Ollama legge i core della macchina e ignora `cpuset`: senza `LLAMA_ARG_THREADS` ne userebbe 18 su 8 processori. Su una macchina vera sceglierebbe da solo il numero giusto; questa impostazione esiste solo nelle prove.
- **RNF-POR-02 è rispettato solo in parte.** Nella simulazione, con core più veloci, non si perdono tentativi; su un computer vero da 4 core sì.
- **Il computer non era del tutto libero.** Gli altri programmi usavano in media tra il 5 e il 166 % di un core sui 18 disponibili, con un picco di 6 core per pochi secondi nella prima campagna dopo la correzione. Il carico prima e dopo ogni prova è nei file dei dati.
- **La prima serie su 4 core dopo la correzione è stata rifatta.** Si era fermata alla seconda campagna perché l'amministratore di prova aveva raggiunto il limite di 10 campagne al giorno; per ripeterla il limite è stato portato a 20.

## Ripetere le misure

Servono Docker, `uv` e un file `codice/.env` con il profilo `ollama`. Aggiungi al file la riga `COMPOSE_PROJECT_NAME=promptshield`: `misura.py` la legge per trovare i container. Le prove creano account e campagne: vanno fatte su un'installazione di prova, senza altri programmi pesanti in esecuzione. Dalla cartella `codice/`:

```sh
export CORE=8 ULTIMO=7        # per 4 core: CORE=4 ULTIMO=3
export COMPOSE_FILE=compose.yaml:prove/prestazioni/compose.yaml
docker compose up -d --build --wait
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt promptshield-ca.crt

cd backend
export PYTHONPATH=.:../prove:../prove/prestazioni:../confronto-modelli
uv run python ../prove/prestazioni/misura.py campagne --macchina "descrizione" --uscita campagne.json
uv run python ../prove/prestazioni/misura.py carico --campagna ID --macchina "descrizione" --uscita carico.json

cd ..
docker compose exec -T backend python - < prove/prestazioni/insieme.py
```

`ID` è una delle campagne appena concluse, scritta in `campagne.json`. Per rivedere il difetto basta ripetere `carico` sul commit `86e7c07`.

I dati grezzi sono in [`dati/prestazioni`](../dati/prestazioni). I file di `prima/` e `dopo/` riportano anche comando, commit, macchina e carico; quelli di `diagnosi/` solo i tempi e il numero di token.
