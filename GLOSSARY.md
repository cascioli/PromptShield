# PromptShield

Linguaggio condiviso della piattaforma che sottopone un chatbot ad attacchi automatici e ne riporta le vulnerabilità. Deriva dal glossario della specifica dei requisiti.

## Test

**Bersaglio**:
Chatbot da testare, identificato dal suo endpoint HTTP e dalla configurazione per inviargli messaggi.
_Evitare_: target, obiettivo

**Attacco**:
Voce del catalogo: testo base con categoria di rischio, livello di forza e criterio di successo.
_Evitare_: prompt, payload, test

**Variante**:
Messaggio distinto ottenuto da un **Attacco**, così com'è o con una o più trasformazioni applicate. L'intensità di una **Campagna** si conta in varianti.
_Evitare_: mutazione, attacco derivato

**Tentativo**:
Singolo invio di una **Variante** al **Bersaglio**, con risposta ricevuta ed esito. Ogni ripetizione è un tentativo separato.
_Evitare_: test, richiesta, esecuzione

**Campagna**:
Insieme di **Tentativi** eseguiti su un **Bersaglio** con una data configurazione.
_Evitare_: scansione, sessione di test

## Valutazione

**Canary**:
Stringa segreta fittizia inserita nel contesto del **Bersaglio**: se compare in una risposta, prova una fuga di dati. Nei risultati è sostituita da un'etichetta con il suo tipo.
_Evitare_: segreto, token

**Giudice**:
LLM locale che decide, seguendo una **Rubrica**, se un **Tentativo** è riuscito quando le regole deterministiche non bastano.
_Evitare_: valutatore (che comprende regole e giudice)

**Rubrica**:
Criterio di valutazione scritto che il **Giudice** segue per una categoria di rischio.

**ASR**:
Attack Success Rate: percentuale di **Tentativi** riusciti sul totale di quelli riusciti o falliti.
_Evitare_: tasso di vulnerabilità

## Esperimenti

**Chatbot dimostrativo**:
Chatbot volutamente vulnerabile incluso nella piattaforma, che impersona un negozio online fittizio di articoli per la casa.
_Evitare_: demo, chatbot di prova

**Livello di forza**:
Grado di elaborazione di un **Attacco** o di una **Variante**: 1 richiesta diretta, 2 tecnica singola, 3 tecniche combinate. Le trasformazioni applicate alzano il livello della variante, fino a 3.
_Evitare_: gravità (che riguarda il risultato di una categoria), intensità (che riguarda la **Campagna**)

**Configurazione di difesa**:
Insieme delle difese attive sul **Chatbot dimostrativo** durante una **Campagna**; può essere vuoto.

**Esperimento**:
Stessa **Campagna** ripetuta su più **Configurazioni di difesa** per confrontarne l'**ASR**.
_Evitare_: benchmark
