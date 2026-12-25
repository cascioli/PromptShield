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
| #7 | RF-CAT-01, RF-CAT-04, classe `Attacco` | `Attacco` ha in più il campo `licenza` e la `revisione`: una modifica crea una nuova revisione e quella vecchia resta | La issue #1 chiede fonte e licenza in ogni voce, e le campagne passate devono conservare gli attacchi della versione usata |
| #7 | RNF-MAN-01, RF-CAT-03 | All'avvio i file YAML aggiungono solo voci nuove; per le voci già presenti vale la base dati | Un riavvio non deve annullare le modifiche fatte dall'interfaccia |
| #7 | RF-CMP-01, issue #1 | Se le varianti di una categoria non si dividono in tre parti uguali, il resto va ai livelli più bassi; se mancano varianti al livello 3, che non ha livelli successivi, la quota torna ai livelli che ne hanno ancora | La issue fissa la divisione tra i livelli e il passaggio ai successivi, non questi due casi |
| #7 | RF-CAT-02 | Una combinazione può applicare più di due trasformazioni | Il requisito chiede le combinazioni senza indicare quante trasformazioni uniscono |
