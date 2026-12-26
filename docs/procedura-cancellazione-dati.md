# Procedura di cancellazione dei dati

Serve a rispettare il requisito RNF-RIS-03: i dati di un utente sono cancellati entro 30 giorni dalla richiesta, backup inclusi. La segue chi gestisce l'installazione, cioè chi risponde al contatto indicato nell'informativa sulla privacy. I comandi si eseguono dalla cartella `codice/`.

## Che cosa viene cancellato e quando

| Dato | Quando |
| --- | --- |
| Account, sessioni, bersagli con intestazioni, system prompt, canary, dichiarazioni e verifica del dominio | Subito, con l'eliminazione dell'account |
| Campagne, tentativi e report dell'utente | Subito, con l'eliminazione dell'account; in ogni caso dopo 90 giorni, salvo una durata diversa scelta dall'amministratore |
| Registro di audit | Le voci restano con azione e istante, senza autore e senza dettagli. Nelle voci di un amministratore che ha sospeso o riattivato l'account sono tolti i dettagli, cioè l'identificativo: nessuna voce riconduce più alla persona |
| Email nella casella di prova | Entro un giorno |
| Backup | Entro 14 giorni dalla creazione |

## Richiesta fatta dall'utente nella piattaforma

L'utente apre "Il tuo account", scrive la password e conferma. La cancellazione è immediata e non serve altro, se non rispettare la durata dei backup.

## Richiesta ricevuta per email

Vale anche per chi non può accedere, ad esempio perché l'account è sospeso.

1. Annota data della richiesta e scadenza, cioè 30 giorni dopo. Il registro delle richieste contiene solo email, data della richiesta e data della cancellazione, e sta fuori dalla piattaforma.
2. Controlla che la richiesta arrivi dall'indirizzo dell'account. Se arriva da un altro indirizzo, scrivi all'indirizzo dell'account e aspetta la conferma.
3. Entro 14 giorni dalla richiesta esegui:

   ```sh
   docker compose exec backend python -m promptshield.account.cancella indirizzo@esempio.it
   ```

   Il comando risponde "Account eliminato." oppure dice perché non ha eliminato nulla.
4. Rispondi all'utente che i dati sono stati cancellati e che le ultime copie nei backup spariscono entro 14 giorni.
5. Quando sono passati 14 giorni dalla cancellazione, elimina la riga dal registro delle richieste.

Cancellazione entro 14 giorni e backup di al massimo 14 giorni fanno 28 giorni: restano 2 giorni di margine sui 30.

## Backup

La piattaforma non crea backup da sola. Se ne fai, rispetta queste regole.

- Crea il backup della sola base dati, in una cartella dedicata e leggibile solo da te:

  ```sh
  mkdir -p -m 700 ../backup
  docker compose exec -T db pg_dump -U promptshield -Fc promptshield > ../backup/promptshield-$(date +%Y%m%d).dump
  ```

- Ogni giorno elimina i backup più vecchi, così nessuno supera i 14 giorni:

  ```sh
  find ../backup -name 'promptshield-*.dump' -mtime +12 -delete
  ```

- Non tenere altre copie, ad esempio in servizi che conservano le versioni precedenti dei file.
- Conserva `CHIAVE_CIFRATURA` separata dai backup: senza la chiave intestazioni, system prompt e canary non si leggono.

### Ripristino

Un backup può contenere utenti cancellati dopo la sua creazione. Prima di riaprire la piattaforma:

1. ferma l'accesso degli utenti e ripristina i dati:

   ```sh
   docker compose stop caddy backend
   docker compose exec -T db pg_restore -U promptshield -d promptshield --clean --if-exists < ../backup/promptshield-AAAAMMGG.dump
   docker compose start backend
   ```

2. ripeti il comando di cancellazione per ogni riga del registro delle richieste con data di cancellazione successiva al backup;
3. riapri l'accesso con `docker compose start caddy`.

Per le eliminazioni fatte dagli utenti nella piattaforma il registro delle richieste non ha una riga. Prima del ripristino leggi quindi dal registro di audit se ce ne sono state dopo il backup:

```sh
docker compose exec db psql -U promptshield -c "SELECT istante FROM voce_audit WHERE azione = 'ELIMINAZIONE_ACCOUNT' ORDER BY istante"
```

Se ce ne sono, usa un backup successivo all'ultima eliminazione. Se non esiste, o se la base dati è persa e il registro non si legge, il ripristino può riportare account già eliminati: scrivi agli indirizzi presenti nel backup che chi aveva eliminato l'account deve dirlo, e ripeti la cancellazione per chi risponde.

## Verifica

- I test `test/account/test_eliminazione.py` e `test/account/test_cancella.py` controllano che dopo la cancellazione nessuna tabella contenga email, identificativi, nomi o URL dell'utente. `test/conservazione` controlla l'eliminazione automatica delle campagne.
- Una volta al mese: nessun backup ha più di 14 giorni e nessuna richiesta nel registro è oltre la scadenza.

## Revisione

| Data | Revisore | Esito |
| --- | --- | --- |
| 26 dicembre 2026 | Simone Cascioli | Approvata senza modifiche |
