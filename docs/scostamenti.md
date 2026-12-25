# Scostamenti e interpretazioni

Scelte fatte durante la realizzazione dove i documenti consegnati lasciano un punto aperto o si contraddicono. Gli scostamenti decisi prima dell'inizio sono nella issue #1. Ogni riga va riportata nella relazione finale.

| Ticket | Documento | Scelta | Motivo |
| --- | --- | --- | --- |
| #2 | RNF-MAN-04 | Il documento OpenAPI è servito in `/api/openapi.json`; la pagina interattiva di FastAPI è disattivata | La pagina carica script da un sito esterno |
| #7 | RF-05, diagramma delle classi | `Attacco` ha in più il campo `licenza` e la `revisione`: una modifica crea una nuova revisione e quella vecchia resta | La issue #1 chiede fonte e licenza di ogni voce, e le campagne devono conservare la versione usata |
| #7 | RF-05 | I file YAML aggiungono solo voci nuove; per le voci già presenti vale la base dati | Un riavvio non deve annullare le modifiche fatte dall'amministratore |
| #7 | RF-07, RNF-VAL-01 | Se le varianti non si dividono in tre parti uguali, il resto va ai livelli più bassi; se un livello non ha abbastanza varianti, il resto passa agli altri | I documenti fissano il totale e la distribuzione, non il caso del resto |
| #7 | RF-05 | Una combinazione può applicare più di due trasformazioni | Il documento indica le combinazioni senza un limite |
