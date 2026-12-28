# Browser provati

RNF-USA-08 chiede le ultime due versioni di Chrome, Firefox, Edge e Safari e la lettura di report e storico su schermi larghi 360 pixel. Qui c'è solo ciò che è stato eseguito davvero: le prove di `codice/prove/browser` del 26 dicembre 2026 e, per Safari, una prova a mano del 28 dicembre 2026.

| Browser | Versione | Dove | Esito |
| --- | --- | --- | --- |
| Google Chrome | 159.0.8154.113 | macOS 27.3.1, browser installato | Superate |
| Google Chrome | 159.0.8154.58 | Ubuntu, macchina della pipeline | Superate |
| Microsoft Edge | 159.0.4402.55 | Ubuntu, macchina della pipeline | Superate |
| Chromium | 161.0.8219.4 | macOS 27.3.1 e Ubuntu, copia di Playwright | Superate |
| Firefox | 162.0.1 | macOS 27.3.1 e Ubuntu, copia di Playwright | Superate |
| WebKit | 27.2 | macOS 27.3.1 e Ubuntu, copia di Playwright | Superate |
| Safari | 27.3.1 | macOS 27.3.1, browser installato | Superata, **a mano**: `safaridriver` non ha aperto la sessione |

Su Safari Simone Cascioli ha completato a mano il flusso principale: registrazione, bersaglio, campagna, report.

Su ogni altro browser sono state eseguite:

- il flusso principale con la sola tastiera: registrazione, bersaglio, test di connessione, campagna, report;
- la lettura di report e storico a 360 pixel, con un telefono emulato e non con un telefono vero.

Su Chromium anche il controllo di ogni pagina in ogni stato: analisi automatica WCAG 2.1 AA (axe), uso da tastiera, fuoco visibile, 360 pixel, spaziatura del testo aumentata, titolo e termini spiegati.

## Che cosa non è dimostrato

- **Safari per intero.** La prova a mano riguarda il flusso principale. L'uso con la sola tastiera e i 360 pixel sono stati provati su WebKit, il motore di Safari, e non su Safari.
- **Le ultime due versioni.** Di ogni browser è stata provata una sola versione principale, quella disponibile.
- **Edge su Windows e macOS.** È stato provato solo su Linux.
- **Tutta la conformità WCAG.** axe trova solo i problemi riconoscibili in automatico. Nessuna prova è stata fatta con un lettore di schermo.
