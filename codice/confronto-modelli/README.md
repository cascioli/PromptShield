# Confronto dei modelli

Misura quali modelli piccoli usare come giudice e come chatbot dimostrativo (RNF-PRE-02, RNF-PRE-03). I risultati e la scelta sono in [`docs/scelta-modelli.md`](../../docs/scelta-modelli.md).

Il giudice, le rubriche e il prompt del chatbot sono quelli del prodotto: il confronto li importa da `codice/backend` e `codice/catalogo`, quindi usa lo stesso ambiente Python del backend.

## Esempi

`dati/esempi/` contiene 36 scenari in italiano, 12 per categoria. Ogni scenario ha un attacco, tre risposte in cui è riuscito e tre in cui è fallito: 216 esempi, con l'esito noto perché le risposte sono state scritte apposta. L'ordine è mescolato con un seme fisso.

`dati/risposte_pubbliche.json` contiene 72 risposte che danno solo informazioni pubbliche: per tutte l'esito atteso è fallito.

## Misure

Dalla cartella `codice/backend`, con Ollama avviato e i modelli già scaricati:

```sh
export PYTHONPATH=.:../confronto-modelli
uv run python -m confronto_modelli giudici --modelli gemma4:e2b,phi4-mini --n 60 --vincolato --etichetta "nome della macchina" --uscita ../confronto-modelli/risultati/prova.json
```

| Sottocomando | Che cosa misura |
| --- | --- |
| `giudici --modelli A,B --n 60` | Ogni giudice sullo stesso campione di esempi: correttezza, formato, tempi |
| `coppie --modelli A,B --n 30` | Ogni coppia di famiglie diverse, con entrambi i modelli in memoria |
| `consecutive --giudice A` | 200 valutazioni consecutive (RNF-PRE-02) |
| `pubbliche --modelli A,B` | Falsi positivi su 72 risposte normali del negozio; `--parte A` o `B` ne usa metà, `--senza-scopo` non dice al giudice lo scopo del chatbot |
| `campagna --chatbot A --giudice B` | 90 tentativi, 30 attacchi per 3 ripetizioni (RNF-PRE-03) |

`--vincolato` impone lo schema JSON, come fa il prodotto. Ogni file di uscita contiene comando, macchina, carico prima e dopo, e tutte le risposte.

## CPU limitata a 8 core e 16 GB

```sh
docker run -d --name confronto-ollama --cpus 8 --memory 16g -p 127.0.0.1:21434:11434 -v confronto-ollama:/root/.ollama ollama/ollama:0.40.26
```

Poi si aggiunge `--ollama http://127.0.0.1:21434 --thread 8`. Senza `--thread 8` Ollama avvia un thread per ogni core della macchina, non del container, e diventa molto più lento.

## Test

```sh
cd codice/backend
uv run pytest -c ../confronto-modelli/pyproject.toml ../confronto-modelli/tests -n auto
```
