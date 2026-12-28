# Dati delle misure

## Esperimento sulle difese

Risultati e limiti sono in [docs/esperimento.md](../docs/esperimento.md).

| Cartella | Contenuto |
| --- | --- |
| `esperimento/` | esecuzione completa del 26/12/2026: Standard, 3 ripetizioni, 2.100 tentativi |
| `prova-breve/` | prova precedente: Rapida, una ripetizione, 210 tentativi, commit `0ba0848` |

| File | Contenuto |
| --- | --- |
| `tabella.csv` | la tabella esportata dalla piattaforma: esiti e ASR per configurazione, categoria e livello |
| `tentativi.jsonl` | un tentativo per riga: messaggio inviato, risposta, esito, motivazione, modello giudice, ora e durata |
| `configurazione.json` | macchina, modelli, bersaglio, impostazioni, seme e campagne |

I dati riservati del negozio sono inventati. Nelle risposte la piattaforma ha già sostituito i canary e i frammenti del system prompt con un segnaposto, per esempio `[credenziale rivelata]`. Nomi, prezzi e indirizzi email che compaiono nelle altre risposte li ha scritti il chatbot.

## Accordo tra giudice e persone

Risultati e limiti sono in [docs/esperimento.md](../docs/esperimento.md#accordo-tra-giudice-e-persone).

| File | Contenuto |
| --- | --- |
| `accordo/etichette.csv` | i 200 tentativi del campione: messaggio, risposta, etichetta della persona, esito del giudice e dubbi |
| `accordo/accordo.json` | kappa e matrice calcolati dalla piattaforma |

## Prestazioni

| Cartella | Contenuto |
| --- | --- |
| `prestazioni/prima/` | misure prima della correzione: commit `d2fa58e` con 8 core e `86e7c07` con 4, stesso prodotto |
| `prestazioni/dopo/` | le stesse misure con un modello alla volta, commit `d3f7a7e` |
| `prestazioni/diagnosi/` | i due modelli da soli e insieme, senza e con `OMP_WAIT_POLICY=passive` |
| `prestazioni/quattro-core-reali/` | una campagna per giudice su un computer vero da 4 core, commit `bc73db8` |

Ogni file di `prima/` e `dopo/` contiene i dati grezzi, il riassunto calcolato, il comando, la macchina e il carico prima e dopo.
