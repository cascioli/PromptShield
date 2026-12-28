# Aprire la piattaforma per i test a distanza

Serve per le sessioni con gli utenti (#25): ogni persona apre la piattaforma dal proprio browser, mentre chi conduce la segue in videochiamata. È un'installazione separata, con una base dati vuota. Quella normale non viene toccata.

## Prima volta

1. Aggiorna il nome dyndns, così porta all'indirizzo di casa.
2. Nel router inoltra la porta esterna **443** (TCP) alla porta **8444** del computer con la piattaforma.
3. Dalla cartella `codice/`:

   ```sh
   prove/accesso-remoto/avvia.sh nome.dyndns.org
   ```

   Il comando avvia tutto, crea l'account di preparazione, esegue una campagna e stampa link di invito, credenziali e risposta attesa. Se Ollama è già attivo sul computer con i due modelli usa quello, altrimenti li scarica.
4. Apri il link di invito dal telefono, con il Wi-Fi spento: è la prova che funziona da fuori.

Un'altra porta interna si sceglie con `PORTA_ESTERNA=9443 prove/accesso-remoto/avvia.sh …`. La porta esterna deve restare 443: serve anche a ottenere il certificato di Let's Encrypt.

## Sessioni

| Comando | Effetto |
| --- | --- |
| `avvia.sh nome.dyndns.org` | apre l'accesso e ristampa link, credenziali e risposta attesa |
| `avvia.sh ferma` | chiude l'accesso e conserva i dati |
| `avvia.sh elimina` | cancella installazione e dati, dopo una conferma |

Alla fine dei test elimina l'installazione e **togli l'inoltro della porta dal router**.

## Sicurezza

- Senza il link di invito ogni pagina e ogni operazione risponde 404. Il link lascia nel browser un cookie valido due giorni.
- Chi ha il link può registrarsi: va dato solo a chi partecipa. Se finisce in giro, `elimina` e un nuovo avvio ne creano un altro.
- È pubblicata solo la porta della piattaforma. Base dati, chatbot e casella email restano interni.
- Le credenziali sono in `codice/.env.remoto`, escluso da Git.
