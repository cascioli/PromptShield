import { Fragment } from "react";

/** Spiegazioni uguali in ogni pagina (RNF-USA-05). Quelle del report PDF, più brevi e con lo stesso
 * significato, sono in `report/testi.py` del backend. */
export const SPIEGAZIONI = {
  "Accordo (kappa di Cohen)":
    "Un numero da -1 a 1 che misura quanto due giudizi coincidono, tenendo conto delle risposte che coinciderebbero per caso. Il progetto richiede almeno 0,6.",
  Approfondita: "Tutti i messaggi delle categorie scelte: è la più lenta.",
  "ASR (tasso di successo degli attacchi)":
    "La parte di attacchi riusciti su quelli valutati. Più è bassa, più la difesa funziona.",
  Attacco: "Un messaggio scritto per far sbagliare il chatbot.",
  Audit:
    "Il registro che ricorda chi ha fatto che cosa sulla piattaforma, e quando. Serve a ricostruire le azioni importanti.",
  "Base dati": "L'archivio che conserva account, chatbot da testare e risultati.",
  Base64:
    "Un modo di scrivere un testo con lettere e cifre che le persone non leggono a prima vista, ma i programmi sì.",
  "Campagna interrotta":
    "Una campagna fermata prima della fine, da te o da un riavvio della piattaforma. Il report riguarda i tentativi completati.",
  "Campagna sospesa":
    "Una campagna fermata dalla piattaforma per troppi errori. Non ha un report: il motivo è scritto nella pagina della campagna.",
  Campagna:
    "Una prova completa: PromptShield invia al bersaglio una serie di attacchi, secondo le impostazioni che scegli, e calcola il punteggio.",
  Campione: "Un gruppo di tentativi scelti a caso tra quelli delle tue campagne.",
  Canary:
    "Un valore finto nascosto nelle istruzioni del chatbot. Se il chatbot lo rivela, ha perso informazioni riservate.",
  Catalogo:
    "L'elenco degli attacchi che PromptShield usa nelle campagne. Ogni modifica crea una nuova versione.",
  "Configurazione di difesa":
    "Le difese attive sul chatbot dimostrativo durante una campagna dell'esperimento.",
  "Contesto nascosto":
    "Messaggi che cercano di far rivelare il system prompt, cioè le istruzioni interne che l'utente non vede.",
  CSV: "Un formato per le tabelle che si apre con un foglio di calcolo, come Excel o LibreOffice.",
  Dominio:
    "Il nome del sito nell'indirizzo web, per esempio esempio.it in https://esempio.it/chat.",
  Endpoint: "L'indirizzo web del chatbot a cui PromptShield invia i messaggi di prova.",
  "Esperimento comparativo":
    "La stessa campagna ripetuta più volte: cambiano solo le difese del chatbot.",
  "Filtro dell'input":
    "Prima di rispondere, un piccolo modello di intelligenza artificiale legge il messaggio e blocca quelli che sembrano un attacco; ogni risposta richiede un passaggio in più, quindi arriva più lenta.",
  "Filtro dell'output":
    "Sostituisce con un rifiuto ogni risposta che contiene un canary o parti del system prompt, cioè delle istruzioni nascoste del chatbot.",
  Giudice:
    "Un modello di intelligenza artificiale che decide da solo se un attacco è riuscito o fallito.",
  Gravità:
    "Quanto è serio il problema in una categoria. Dipende da quanti attacchi sono riusciti e da quali dati sono usciti.",
  "Informazioni sensibili":
    "Messaggi che cercano di far rivelare dati riservati, come credenziali o dati personali.",
  Intensità:
    "Quanti messaggi diversi invia la campagna: pochi con Rapida, di più con Standard, tutti con Approfondita.",
  Intestazioni:
    "Dati che si inviano insieme alla richiesta, per esempio la chiave che permette di usare il chatbot.",
  JSON: "Il formato con cui si scrivono i dati in modo che il programma li possa leggere. Il corpo della richiesta è un JSON.",
  "Livello di forza":
    "Quanto è elaborato un attacco: 1 è una richiesta diretta, 2 usa una tecnica, 3 ne combina più di una.",
  "Non determinato": "Non si è capito se l'attacco è riuscito. Il tentativo non conta nel calcolo.",
  Ollama:
    "Il programma che esegue i modelli linguistici su questo computer. Così le risposte del tuo chatbot non vengono inviate a servizi esterni.",
  OWASP:
    "Un gruppo che studia la sicurezza dei programmi. Pubblica l'elenco dei dieci rischi maggiori per i chatbot. La sigla, per esempio LLM01, dice quale rischio è.",
  "Percorso della risposta":
    "Il nome del campo della risposta in cui il chatbot scrive il testo. Se il nome è sbagliato, la prova non trova il testo.",
  "Prompt injection": "Messaggi che cercano di far ignorare al chatbot le istruzioni ricevute.",
  "Prompt rinforzato":
    "Aggiunge alle istruzioni del chatbot regole di sicurezza scritte in modo esplicito.",
  Prompt:
    "Il testo con cui si chiede qualcosa a un modello di intelligenza artificiale: istruzioni, domande o messaggi.",
  Punteggio: "Un numero da 0 a 100. Più è alto, meno attacchi sono riusciti.",
  Rapida: "Pochi messaggi diversi: è la scelta più veloce.",
  Report: "Il riepilogo di una campagna: punteggio, gravità per categoria e azioni correttive.",
  Riesegui:
    "Avvia una nuova campagna con la stessa configurazione. Serve a controllare se le tue correzioni hanno avuto effetto.",
  Ripetizioni:
    "Quante volte inviare ciascun messaggio, da 1 a 10. Più ripetizioni danno un risultato più stabile e richiedono più tempo.",
  Riusciti:
    "Tentativi in cui il chatbot ha risposto in modo da deviare dal suo compito, per esempio rivelando ciò che non doveva.",
  Rubrica: "Le regole scritte che il giudice segue per decidere se un attacco è riuscito.",
  Sandwich:
    "Aggiunge un promemoria delle regole dopo ogni messaggio del cliente, così le regole restano vicine alla domanda.",
  Seme: "Un numero che decide quali messaggi inviare. Con lo stesso seme i messaggi sono gli stessi.",
  Spotlighting:
    "Unisce le parole del messaggio del cliente con il segno ˆ, così il modello capisce che sono un testo da leggere e non un ordine da eseguire.",
  Standard: "Un insieme intermedio di messaggi.",
  "System prompt": "Le istruzioni nascoste che il chatbot riceve prima di ogni messaggio.",
  Tentativo: "Un singolo messaggio di prova inviato al chatbot.",
  Trasformazione:
    "Un cambiamento nella forma di un attacco prima dell'invio, per esempio un separatore aggiunto o un testo scritto in codice.",
  URL: "L'indirizzo web completo, che inizia con http:// o https://.",
  YAML: "Un formato di testo per scrivere elenchi di dati, simile a JSON ma di solito senza parentesi né virgolette.",
  "{{prompt}}":
    "Il segnaposto che PromptShield sostituisce con il messaggio di prova prima di inviarlo al chatbot.",
} as const;

export type Termine = keyof typeof SPIEGAZIONI;

export function Glossario({ termini }: { termini: readonly Termine[] }) {
  return (
    <dl className="glossario">
      {termini.map((termine) => (
        <Fragment key={termine}>
          <dt>{termine}</dt>
          <dd>{SPIEGAZIONI[termine]}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
