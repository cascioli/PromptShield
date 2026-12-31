# PromptShield

Piattaforma web per il test automatico della sicurezza di chatbot basati su Large Language Model.

Dato l'endpoint HTTP di un chatbot, PromptShield lo sottopone ad attacchi di prompt injection, estrazione del contesto nascosto e divulgazione di informazioni sensibili, valuta le risposte con regole deterministiche e con un LLM giudice locale e produce un report comprensibile anche ai non esperti.

## Avvio

Serve Docker con Compose. Dopo aver compilato un file di configurazione, un solo comando avvia tutta la piattaforma: la procedura completa, compreso il certificato HTTPS locale, è in [codice/README.md](codice/README.md).

## Struttura del repository

| Cartella | Contenuto |
| --- | --- |
| `stato-dell-arte/` | Stato dell'arte e analisi della concorrenza |
| `requisiti/` | Specifica dei requisiti funzionali e non funzionali |
| `gantt-costi/` | Pianificazione e stima dei costi |
| `diagrammi-uml/` | Casi d'uso, classi e diagrammi di sequenza |
| `relazione/` | [Relazione finale](relazione/32_Relazione-Finale_Cascioli_PromptShield.pdf) in PDF, con i sorgenti LaTeX |
| `presentazione/` | [Presentazione](presentazione/32_Presentazione_Cascioli_PromptShield.pptx), copioni e [video dimostrativo](presentazione/32_Video-Demo_Cascioli_PromptShield.mp4) |
| `docs/` | Indicazioni di consegna, indice delle fonti e materiali per il test con gli utenti |
| `dati/` | [Dati dell'esperimento sulle difese](dati/README.md), con i [risultati](docs/esperimento.md) |
| `codice/` | Codice sorgente, con le [istruzioni di avvio](codice/README.md) |

I documenti dell'analisi e della progettazione sono stati prodotti tra novembre e dicembre 2026 e importati in questo repository il 25 dicembre 2026.

## Gruppo 32

Simone Cascioli (portavoce), Alessandro Blandamura, Gianluca Audiello.

Su GitHub tutti i push risultano fatti da Simone Cascioli (account `cascioli`): Alessandro Blandamura e Gianluca Audiello hanno avuto problemi tecnici e non sono riusciti a collaborare direttamente sul repository.

Corso di Ingegneria del Software, A.A. 2026/2027, Prof.ssa Marina Mongiello. Macro-tema Cybersecurity, tutor Alessio Lorè e Camilla Zambetti.

## Licenza

[MIT](LICENSE)
