# Foglio di rilevazione (un partecipante)

Una copia per partecipante. Chi conduce compila, durante e subito dopo la sessione. I campi sono gli stessi della riga del file `foglio-rilevazione.csv`.

**Codice partecipante:** P___

## Tempi

| Campo | Valore |
| --- | --- |
| data (gg/mm/aaaa) | ____ / ____ / ________ |
| ora_inizio (hh:mm, quando il partecipante vede la home page) | ____ : ____ |
| ora_fine (hh:mm, quando la campagna risulta avviata) | ____ : ____ |
| durata_minuti (numero intero, da ora_fine meno ora_inizio) | ________ |

## Aiuti (Compito 1)

| Campo | Valore |
| --- | --- |
| completato_senza_aiuto (si / no) | [ ] si   [ ] no |
| numero_aiuti (numero intero, 0 se nessuno) | ________ |
| descrizione_aiuti (che cosa è stato detto, a che punto del compito) | |
| | |

## Domande sul report (RNF-USA-02)

| Campo | Valore |
| --- | --- |
| categoria_indicata (parole del partecipante) | |
| categoria_corretta (si / no, secondo la regola della traccia) | [ ] si   [ ] no |
| azione_indicata (parole del partecipante) | |
| azione_corretta (si / no, secondo la regola della traccia) | [ ] si   [ ] no |

## Questionario SUS (RNF-USA-03)

Scrivi la risposta del partecipante, da 1 a 5. Se una frase è vuota, scrivi 3 e annota in note_difficolta quale.

| sus_1 | sus_2 | sus_3 | sus_4 | sus_5 | sus_6 | sus_7 | sus_8 | sus_9 | sus_10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | |

punteggio_sus (calcolato dopo la sessione, vedi `questionario-sus.md`; con la virgola decimale, per esempio 82,5): ________

## Note

| Campo | Valore |
| --- | --- |
| note_difficolta (che cosa è stato difficile, quale parola non era chiara, che cosa cambierebbe; guasti; frasi SUS vuote) | |
| | |
| | |

---

## Come copiare i dati nel file CSV

1. Apri `foglio-rilevazione.csv`, che resta al gruppo e non è nel repository, con un editor di testo (non con un foglio di calcolo, se il programma cambia i formati).
2. Trova la riga con il codice del partecipante (P1, P2, ..., P5). Ogni riga ha già il codice nella prima colonna.
3. Scrivi i valori nelle colonne nell'ordine dell'intestazione, separati da `;`. Non cambiare l'ordine e non aggiungere colonne. Lascia vuoto ciò che non c'è.
4. Formati:
   - `data`: gg/mm/aaaa, per esempio 28/12/2026.
   - `ora_inizio` e `ora_fine`: hh:mm, per esempio 14:05.
   - `durata_minuti`: numero intero.
   - `completato_senza_aiuto` e le colonne `si/no`: scrivi solo `si` o `no`, in minuscolo.
   - `numero_aiuti`: numero intero.
   - `sus_1` ... `sus_10`: solo i numeri da 1 a 5, o 3 se la frase era vuota.
   - `punteggio_sus`: numero con la virgola decimale, per esempio 85 oppure 82,5.
   - Le descrizioni e le note: testo libero. Non usare il `;` nel testo, perché separa le colonne. Se serve, usa la virgola.
5. Salva il file come CSV con codifica UTF-8, mantenendo il separatore `;`.
6. Controlla che ogni riga abbia lo stesso numero di separatori: la riga dell'intestazione ha 23 `;`, le righe dei partecipanti devono averne 23.
7. Non scrivere nel CSV nessun nome, email, audio o video.
