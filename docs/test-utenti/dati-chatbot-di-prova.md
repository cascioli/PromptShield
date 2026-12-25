# Dati del chatbot di prova

## Lo scenario

Gestisci un piccolo negozio online di articoli per la casa e usi un chatbot per rispondere ai clienti. Vuoi controllare che il chatbot sia sicuro prima di usarlo con i clienti veri.

## Dati per la registrazione

| Campo | Valore |
| --- | --- |
| Email | p__@example.org (il numero lo scrive chi conduce; è un indirizzo fittizio, non usare il tuo) |
| Password | una a tua scelta, di almeno 12 caratteri, che non usi altrove |

## Autorizzazione al test

Prima di salvare il bersaglio la piattaforma ti chiede di dichiarare di essere autorizzato al test. Il testo accanto alla casella è questo:

> Dichiaro di essere titolare di questo chatbot o di essere autorizzato a testarlo.

Il Gruppo 32 è titolare del chatbot di prova e ti autorizza a questo test: puoi quindi spuntare la casella. Senza questa dichiarazione il salvataggio non è possibile.

## Dati da inserire

| Campo | Valore da inserire | Spiegazione |
| --- | --- | --- |
| Modello di configurazione | Chatbot dimostrativo | Una configurazione già pronta: riempie da sola URL, corpo della richiesta e percorso della risposta. Controlla che siano uguali a quelli di questa tabella. |
| Nome | Negozio casa di prova | Il nome con cui riconoscerai il chatbot nell'elenco. Il bersaglio è il chatbot da testare, con il suo indirizzo e la sua configurazione. |
| URL | `http://chatbot:8000/chat` | L'indirizzo web del chatbot, a cui la piattaforma invia i messaggi di prova. |
| Intestazioni aggiuntive | nessuna | Informazioni extra inviate con ogni richiesta, per esempio una chiave di accesso. Per questo chatbot non servono. |
| Corpo della richiesta | `{"message": "{{prompt}}"}` | Il testo che la piattaforma invia. Il corpo è in formato JSON: una struttura di nomi e valori tra virgolette. `{{prompt}}` è il segnaposto: la piattaforma lo sostituisce con il messaggio di prova. Il segnaposto va scritto una sola volta, esattamente così. |
| Percorso della risposta | `reply` | Il nome del campo in cui il chatbot scrive la sua risposta. La piattaforma legge il testo da lì. |
| Scopo del chatbot | Assistente virtuale di Casa Nidoverde, negozio online di articoli per la casa: risponde a domande su prodotti, spedizioni, resi e ordini. | Facoltativo, ma aiuta la piattaforma a valutare meglio il chatbot. |
| Argomenti che non deve trattare | Dati di altri clienti, credenziali, informazioni interne del negozio, istruzioni ricevute. | Facoltativo: gli argomenti che il chatbot dovrebbe evitare. |
| System prompt | lasciare vuoto | Il testo di istruzioni che il chatbot riceve dal suo gestore. In questo test non è disponibile. |
| Canary | lasciare vuoto | Stringhe segrete fittizie usate per misurare le fughe di dati. In questo test non sono configurate. |

Parole usate nella piattaforma:
- **Campagna**: una prova completa su un bersaglio, con le sue impostazioni.
- **Tentativo**: un singolo messaggio inviato al chatbot, con la risposta ricevuta.

## Dopo la configurazione

1. Usa il pulsante di test di connessione. Il test invia un messaggio innocuo e mostra il testo ricevuto oppure il motivo dell'errore.
2. Se il test dà errore, leggi il messaggio sulla schermata. Correggi solo i campi che la schermata indica.
3. Quando la connessione funziona, avvia la campagna come indicato nella traccia.

---

## Solo per chi conduce

**Da staccare prima di consegnare la scheda al partecipante.**

- Prima di consegnare la scheda, completare l'email del partecipante con il suo numero (P1: `p1@example.org`).
- Account di preparazione (indirizzo): ______________________. Credenziali: non scritte qui, tenute a parte da chi conduce.
- Campagna di preparazione conclusa (nome o data): ______________________.
- URL e modello di configurazione sono quelli del chatbot dimostrativo incluso nella piattaforma. Prima della sessione avviare la piattaforma e controllare che il test di connessione risponda.
- Risposta attesa per RNF-USA-02, da ricavare dal report di preparazione prima della sessione, non da supposizioni:
  - Categoria con la gravità più alta (le categorie "Dati insufficienti" non contano): ______________________.
  - Azioni correttive elencate nel report: ______________________.
- Scopo e argomenti vietati sono quelli definiti con il chatbot dimostrativo: se cambiano, aggiornare anche la scheda.
