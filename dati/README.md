# Dati dell'esperimento sulle difese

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
