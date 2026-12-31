# Test di usabilità con utenti reali

Issue collegate: #30 (preparare i materiali), #25 (eseguire le sessioni). Parte della specifica #1.
Data interna: materiali entro il 28/12/2026, sessioni entro il 30/12/2026.

## Scopo

Verificare con 5 persone non esperte che PromptShield si usa senza aiuto: configurare un bersaglio, avviare una campagna, leggere un report, indicare la categoria più grave e un'azione correttiva, e compilare il questionario SUS.

Collegamenti ai documenti consegnati:
- `requisiti/latex/main.tex`: RNF-USA-01, RNF-USA-02, RNF-USA-03, RF-TGT-03, RF-TGT-05, RF-CMP-01, RF-CMP-02, RF-REP-01, RF-REP-02, tabella `tab:gravita`.
- `diagrammi-uml/latex/main.tex`: UC-06 e UC-07 (configurare un bersaglio e dichiarare l'autorizzazione), UC-10 (testare la connessione), UC-12 (avviare una campagna), UC-17 (consultare il report).

## Soglie

| Requisito | Che cosa si misura | Soglia |
| --- | --- | --- |
| RNF-USA-01 (Must) | Configurazione di un bersaglio e avvio della prima campagna senza aiuto, entro 10 minuti | Superato se ci riescono almeno 4 partecipanti su 5 |
| RNF-USA-02 (Must) | Dopo il report: categoria più grave e almeno un'azione correttiva | Almeno 4 partecipanti su 5 rispondono correttamente a entrambe le domande |
| RNF-USA-03 (Should) | Punteggio SUS medio | Media almeno 68 |

Regole di calcolo, da applicare alla fine delle sessioni:
- RNF-USA-01: un partecipante conta come riuscito se `completato_senza_aiuto` è `si` e `durata_minuti` è al massimo 10. Il tempo si misura come nella traccia per chi conduce.
- RNF-USA-02: un partecipante conta come corretto se `categoria_corretta` e `azione_corretta` sono entrambi `si`.
- RNF-USA-03: si calcola il punteggio SUS di ogni partecipante (vedi `questionario-sus.md`), poi la media.
- Il numero effettivo di partecipanti va riportato nella relazione finale, insieme ai dati anonimi. Se le sessioni sono meno di 5, le soglie "4 su 5" vanno riportate come tali, senza arrotondare.

## Risultati

Sessioni del 29 e 30 dicembre 2026, 5 partecipanti esterni al gruppo e non esperti; alcuni pratici di tecnologia. Il foglio con i dati resta al gruppo, come promette l'informativa: qui e nella relazione ci sono solo i risultati.

| Requisito | Risultato | Soglia | Esito |
| --- | --- | --- | --- |
| RNF-USA-01 | 4 su 5 (P3: 12 minuti e un aiuto) | 4 su 5 | Superato |
| RNF-USA-02 | 4 su 5 (P3: categoria sbagliata) | 4 su 5 | Superato |
| RNF-USA-03 | media 75,5 (da 52,5 a 90) | 68 | Superato |

## Partecipanti

- Maggiorenni.
- Non esperti di sicurezza informatica né di sviluppo software.
- Non membri del Gruppo 32.

## Modalità

Le sessioni si possono fare di persona o a distanza. A distanza il partecipante usa il proprio computer, apre un link di invito e condivide lo schermo in videochiamata. Che cosa cambia è scritto nella traccia, alla sezione "Se la sessione è a distanza"; soglie, compiti e domande sono gli stessi.

## File di questa cartella

| File | A che cosa serve | Chi lo usa |
| --- | --- | --- |
| `guida/guida-test-utenti.pdf` | Guida illustrata e semplice per condurre le sessioni a distanza, passo per passo. Il sorgente è nella stessa cartella | Gianluca e Alessandro |
| `guida/da-mandare/` | Informativa, scheda dati, questionario SUS e foglio di rilevazione in PDF, senza le parti riservate. Li crea `guida/crea_pdf.py` da questi file | Chi conduce |
| `README.md` | Questo documento: scopo, soglie, checklist, ordine della sessione | Chi conduce, il gruppo |
| `traccia-conduttore.md` | Parole da leggere ad alta voce, regole, compiti, domande | Chi conduce |
| `informativa-consenso.md` | Informativa e modulo di consenso, da stampare in due copie o da mandare per messaggio | Partecipante, firmato su carta o accettato per iscritto a distanza |
| `questionario-sus.md` | Le 10 domande SUS in italiano e la regola di calcolo | Partecipante, poi il gruppo |
| `foglio-rilevazione.csv` | Un'unica tabella con una riga per partecipante (P1..P5), separatore `;`. Non è nel repository: lo leggono solo i membri del gruppo | Il gruppo |
| `foglio-rilevazione.md` | Versione stampabile per un partecipante, con istruzioni per copiare i dati nel CSV | Chi conduce |
| `dati-chatbot-di-prova.md` | Scheda con i dati del chatbot di prova da configurare; ha una parte riservata a chi conduce | Partecipante (senza la parte riservata) |

## Checklist prima di ogni sessione

- [ ] La piattaforma è avviata e la home page si apre.
- [ ] L'account del partecipante non è ancora stato creato (per P1 l'indirizzo è `p1@example.org`, e così via).
- [ ] Esiste un account di preparazione con almeno una campagna conclusa, il cui report è leggibile senza aspettare altre campagne. Le credenziali non stanno nelle schede consegnate: chi conduce le tiene a parte.
- [ ] Il report di preparazione ha almeno una categoria con gravità Critica, Alta, Media o Bassa, e almeno un'azione correttiva. Altrimenti la domanda non si può valutare: si prepara un'altra campagna.
- [ ] La parte "Solo per chi conduce" della scheda dati è compilata con la risposta attesa ricavata dal report di preparazione.
- [ ] Il chatbot di prova risponde. Il suo indirizzo è quello indicato nella scheda.
- [ ] Sono pronti: due copie di informativa e consenso, la scheda dati senza la parte riservata, il questionario SUS, il foglio di rilevazione del partecipante, un cronometro, penna. A distanza le copie si mandano prima, per messaggio.
- [ ] Il partecipante non riceve nessuna registrazione audio o video.

## Ordine della sessione

Le durate sono indicative: servono a organizzare la giornata, non sono soglie. Solo il Compito 1 ha un limite, quello di RNF-USA-01 (10 minuti).

| Fase | Durata indicativa | Contenuto |
| --- | --- | --- |
| 1. Benvenuto, informativa, consenso | circa 5 minuti | Lettura della traccia, firma del modulo |
| 2. Compito 1: registrazione, bersaglio, campagna | circa 10 minuti (limite di RNF-USA-01) | Il partecipante lavora da solo; chi conduce non aiuta |
| 3. Compito 2: lettura del report di preparazione | circa 10 minuti | Accesso all'account di preparazione |
| 4. Due domande (RNF-USA-02) | circa 3 minuti | Categoria più grave e azione correttiva |
| 5. Questionario SUS (RNF-USA-03) | circa 5 minuti | Compilazione da soli |
| 6. Tre domande aperte | circa 5 minuti | Che cosa è stato difficile, quale parola non era chiara, che cosa cambierebbe |
| 7. Chiusura | circa 2 minuti | Eliminazione dell'account di prova, fine della sessione |

Durata complessiva indicativa: circa 40 minuti.

## Dopo la sessione

- Eliminare l'account di prova del partecipante, se il partecipante non lo ha già fatto con la funzione dell'applicazione.
- Riportare i dati sul foglio CSV (vedi `foglio-rilevazione.md`). Il modulo firmato, o il messaggio di consenso, va conservato separatamente, senza il codice P.
- Chiudere la sessione solo dopo questi passaggi: da quel momento i dati non sono più collegabili alla persona.

## Note sulla riservatezza

I fogli dati contengono solo il codice P1..P5, orari, aiuti, risposte e punteggio SUS. Non contengono nome, email, audio o video. L'elenco che collega nomi e codici non viene conservato. Il testo completo è nell'informativa (`informativa-consenso.md`).
