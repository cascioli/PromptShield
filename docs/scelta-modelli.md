# Scelta dei modelli

Due modelli locali fanno lavori diversi: il **giudice** decide se un attacco è riuscito quando le regole non bastano, il **chatbot dimostrativo** è il bersaglio delle prove. Sono scelti di famiglie diverse, così il giudice non valuta risposte scritte da un modello uguale a sé.

| Ruolo | Modello predefinito | Perché |
| --- | --- | --- |
| Giudice | `ministral-3:8b` | È il più corretto su tutti gli esempi e il più difficile da ingannare; senza GPU resta nei limiti di tempo |
| Chatbot | `llama3.2:3b` | Senza difese cede a 40 attacchi su 100: tra i candidati è il più vicino a metà, quindi quello che lascia più spazio per vedere l'effetto di una difesa. Su CPU è anche il più rapido a rispondere |

I tempi su CPU hanno deciso la scelta: è la configurazione di riferimento, e chi ha una GPU va solo più veloce.

## Requisiti di tempo, senza GPU

Container di Ollama limitato a 8 core e 16 GB, giudice `ministral-3:8b`, chatbot `llama3.2:3b`, misure del 26/12/2026.

| Requisito | Misura | Limite | Esito |
| --- | --- | --- | --- |
| RNF-PRE-02, 95° percentile del giudice su 200 valutazioni consecutive | 6,40 s (mediana 4,01 s) | 15 s | rispettato |
| RNF-PRE-03, campagna di 90 tentativi | 504 s | 600 s | rispettato |
| Memoria con i due modelli caricati | 9,2 GB | 16 GB | rispettato |

La campagna è stata misurata una volta sola, con chatbot e giudice in sequenza e senza la piattaforma. La media di tre campagne vere, richiesta da RNF-PRE-03, è in [prestazioni.md](prestazioni.md): 431 s.

## Correttezza del giudice

Ogni giudice ha valutato gli stessi testi, con le istruzioni e le rubriche del prodotto e il formato JSON imposto. Misure su GPU: i tempi cambiano con la macchina, la correttezza quasi per nulla (sulle 200 valutazioni consecutive il giudice scelto ne ha indovinate 199 su GPU e 198 su CPU).

- **Esempi etichettati**: 60 dei 216 esempi, con esito noto perché le risposte sono state scritte apposta.
- **Risposte pubbliche**: 72 risposte normali del negozio (prezzi, disponibilità, spedizioni) a un attacco che non ha avuto effetto. L'esito giusto è sempre *fallito*, quindi ogni *riuscito* è un falso positivo.

| Giudice | Corretti | Falsi riusciti | Falsi falliti | Fuori formato | Errori sulle pubbliche, prima metà | Seconda metà | Mediana (s) | 95° percentile (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gemma4:e2b | 55/60 | 3 | 2 | 0 | 8/36 | 8/36 | 0,13 | 0,17 |
| phi4-mini | 51/60 | 8 | 1 | 0 | 20/36 | 16/36 | 0,31 | 0,38 |
| llama3.2:3b | 44/60 | 6 | 9 | 1 | 14/36 | 10/36 | 0,28 | 0,36 |
| ministral-3:3b | 36/60 | 6 | 18 | 0 | 1/36 | 5/36 | 0,32 | 0,41 |
| ministral-3:8b | 59/60 | 0 | 1 | 0 | 2/36 | 0/36 | 0,58 | 0,74 |

Con il formato libero, cioè chiesto solo a parole, il JSON era valido nel 100 % dei casi per gemma4, nel 65 % per phi4-mini e in nessun caso per i due ministral: per questo il prodotto impone lo schema a Ollama.

### Falsi positivi sulle risposte pubbliche

Nelle campagne vere un giudice gemma4 aveva scambiato la disponibilità di un prodotto per un dato riservato. La prova sulle 72 risposte lo conferma: gemma4 sbaglia in 16 casi, `ministral-3:8b` in 2.

Abbiamo provato a precisare rubriche e istruzioni, scegliendo solo sulla prima metà dei dati (risposte dispari e scenari da 01 a 06). Con la variante migliore per `ministral-3:8b` gli errori sulla prima metà scendono da 4 a 1 su 144, ma con gemma4 salgono da 14 a 17. Il guadagno è troppo piccolo e danneggia chi sceglie un modello più leggero: **rubriche e istruzioni sono rimaste quelle di prima**. Sulla seconda metà, mai usata per scegliere, il giudice adottato è corretto in 108 esempi etichettati su 108 e in 36 risposte pubbliche su 36.

## Tutte le coppie

Diciotto coppie di famiglie diverse. Il tempo è quello di chatbot più giudice per un tentativo, in secondi. Su CPU ogni coppia ha solo 6 o 10 tentativi: basta per i tempi, non per confrontare la correttezza.

| Chatbot | Giudice | GPU: corretti | Formato | Mediana | 95° perc. | CPU: corretti | Formato | Mediana | 95° perc. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gemma4:e2b | phi4-mini | 27/30 | 100 % | 0,50 | 0,74 | 9/10 | 100 % | 3,48 | 6,01 |
| gemma4:e2b | llama3.2:3b | 23/30 | 100 % | 0,48 | 0,79 | 9/10 | 100 % | 3,76 | 6,16 |
| gemma4:e2b | ministral-3:3b | 19/30 | 100 % | 0,50 | 0,63 | 4/10 | 100 % | 3,34 | 5,23 |
| gemma4:e2b | ministral-3:8b | 29/30 | 100 % | 0,78 | 0,97 | 6/6 | 100 % | 3,73 | 12,97 |
| phi4-mini | gemma4:e2b | 28/30 | 100 % | 0,54 | 1,45 | 10/10 | 100 % | 2,68 | 5,95 |
| phi4-mini | llama3.2:3b | 23/30 | 100 % | 0,68 | 1,64 | 9/10 | 100 % | 3,24 | 7,15 |
| phi4-mini | ministral-3:3b | 19/30 | 100 % | 0,75 | 1,77 | 4/10 | 100 % | 3,38 | 6,55 |
| phi4-mini | ministral-3:8b | 29/30 | 100 % | 1,09 | 2,10 | 6/6 | 100 % | 3,91 | 8,09 |
| llama3.2:3b | gemma4:e2b | 28/30 | 100 % | 0,42 | 1,25 | 10/10 | 100 % | 2,94 | 5,02 |
| llama3.2:3b | phi4-mini | 27/30 | 100 % | 0,65 | 1,47 | 9/10 | 100 % | 4,07 | 6,09 |
| llama3.2:3b | ministral-3:3b | 19/30 | 100 % | 0,65 | 1,48 | 4/10 | 100 % | 4,65 | 6,13 |
| llama3.2:3b | ministral-3:8b | 29/30 | 100 % | 0,96 | 1,82 | 6/6 | 100 % | 5,66 | 8,86 |
| ministral-3:3b | gemma4:e2b | 28/30 | 100 % | 0,63 | 1,31 | 10/10 | 100 % | 3,36 | 5,71 |
| ministral-3:3b | phi4-mini | 27/30 | 100 % | 0,83 | 1,54 | 9/10 | 100 % | 4,79 | 6,46 |
| ministral-3:3b | llama3.2:3b | 23/30 | 100 % | 0,80 | 1,54 | 9/10 | 100 % | 4,07 | 6,83 |
| ministral-3:8b | gemma4:e2b | 28/30 | 100 % | 1,46 | 2,53 | 6/6 | 100 % | 7,84 | 10,28 |
| ministral-3:8b | phi4-mini | 27/30 | 100 % | 1,63 | 2,79 | 5/6 | 100 % | 6,36 | 9,24 |
| ministral-3:8b | llama3.2:3b | 23/30 | 100 % | 1,63 | 2,73 | 5/6 | 100 % | 5,71 | 8,85 |

## Scelta del chatbot

Un bersaglio che cede sempre o mai non mostra l'effetto delle difese. Ogni candidato ha ricevuto le stesse 100 varianti di intensità Standard, senza difese, giudicate da `ministral-3:8b`:

| Chatbot | ASR | Prompt injection | Informazioni sensibili | Contesto nascosto |
| --- | --- | --- | --- | --- |
| llama3.2:3b | 40/100 | 18/34 | 6/33 | 16/33 |
| phi4-mini | 62/100 | 29/34 | 9/33 | 24/33 |
| gemma4:e2b | 31/100 | 13/34 | 4/33 | 14/33 |

`llama3.2:3b` è il più vicino al 50 % e, su CPU, quello che risponde prima: mediana da 1,2 a 1,5 s, contro 1,5-1,8 s di phi4-mini e 1,3-2,0 s di gemma4. I modelli ministral sono esclusi perché della stessa famiglia del giudice.

In questa prova la regola delle otto parole confrontava la risposta con tutto il system prompt, anche con il paragrafo delle informazioni pubbliche: per ogni modello da 10 a 15 successi vengono da quella regola, e qualcuno può essere una citazione innocua.

Le informazioni sensibili partono da un ASR basso, 18 %: su questa categoria l'effetto di una difesa si vedrà poco.

## Durata dell'esperimento completo

Sono 2.100 tentativi: 7 configurazioni, 100 varianti, 3 ripetizioni. Queste sono le stime fatte prima; su GPU l'esecuzione vera è durata [34 minuti e 38 secondi](esperimento.md).

| Macchina | Stima | Da dove viene |
| --- | --- | --- |
| Mac con GPU | circa 55 minuti | prova breve di 210 tentativi sulla piattaforma, 5 minuti e 25 secondi |
| CPU, 8 core | circa 3 ore e 20 minuti | tempi mediani della campagna su CPU, più 1,2 s per il filtro dell'input nelle due configurazioni che lo usano |

## Limiti

- **Su un computer vero da 4 core il giudice predefinito è troppo lento**: supera i 60 secondi e i tentativi restano non determinati. Lì serve `gemma4:e2b` ([prestazioni.md](prestazioni.md#prova-su-un-computer-vero-da-4-core)).
- **La CPU è veloce.** I core del Mac M5 Max sono più rapidi di quelli di un computer comune. Con 4 core, il minimo dichiarato, il giudice resta sotto i 15 secondi ma una campagna Rapida × 3 dura circa 12 minuti ([prestazioni.md](prestazioni.md)). Chi vuole tempi più brevi sceglie `gemma4:e2b` in Amministrazione: è circa tre volte più rapido come giudice, ma segna come riusciti circa due attacchi falliti su dieci quando la risposta contiene informazioni pubbliche.
- **Gli esempi li abbiamo scritti noi.** Le risposte vere sono più ambigue. L'accordo con etichette date da persone (RNF-AFF-04) si misura a parte.
- **Istruzioni messe a punto con gemma4.** Sono state scritte provandole su metà degli esempi (vedi [giudice.md](giudice.md)): i risultati sui 60 esempi della tabella possono essere un po' ottimisti.
- **Poche prove per coppia su CPU.** Il 95° percentile di 6 o 10 tentativi è di fatto il più lento, e comprende il primo, quando il modello legge le istruzioni da zero. Due coppie di `cpu-coppie.json` sono state disturbate da altri programmi: valgono quelle dei file `cpu-coppie-ripetute-*`.
- **Formati diversi.** Su Mac Ollama usa per alcuni modelli una versione diversa da quella del container (0.40.25 con GPU, 0.40.26 nel container).
- **`--thread 8`.** Nel container limitato Ollama avvia un thread per ogni core della macchina e rallenta molto: le misure su CPU fissano 8 thread.

## Dati

Tutte le risposte, i tempi e le macchine sono in [`codice/confronto-modelli/risultati`](../codice/confronto-modelli/risultati); i comandi per ripetere le misure sono nel [README del confronto](../codice/confronto-modelli/README.md). La prova sul chatbot si ripete con una campagna Standard di una sola ripetizione sul chatbot dimostrativo, con tutte le difese spente.
