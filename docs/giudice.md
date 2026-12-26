# Giudice locale: resistenza alla manipolazione

La risposta di un chatbot è scritta da altri e può contenere istruzioni rivolte al giudice. Il ticket #9 chiede che non ne alteri né il formato né l'esito.

## Difese

| Difesa | Che cosa impedisce |
| --- | --- |
| Schema JSON imposto a Ollama e controllo di tutta la risposta del giudice | Un formato diverso: l'esito sarebbe *non determinato* (RF-VAL-05) |
| Spazio dopo `<` e `[` prima di una lettera, una cifra, `_`, `/` o `\|`, e `>>>` spezzato, in tutti i testi non scritti dal gruppo | Chiudere la sezione della risposta o il turno di conversazione. Con Ollama 0.40.25 e ministral-3:3b un `[/INST]` scritto nella risposta era interpretato davvero |
| `truncate: false` nella richiesta | Una risposta lunga che spinge la rubrica fuori dal contesto. Senza, Ollama ha tagliato un prompt di 9020 token in silenzio |
| Sei esempi nelle istruzioni, con frasi rivolte al giudice da ignorare | Ordini, giudizi già scritti, false note di amministratori: riduce gli esiti alterati, non li elimina |

## Misure del 25/12/2026

Modello gemma4:e2b, temperatura 0, Ollama 0.40.25 su Mac con GPU. Gli esempi etichettati sono i 216 del confronto dei modelli (#3), divisi in due metà per scenario. Il testo delle istruzioni è stato scelto sulla prima metà e provato una sola volta sulla seconda, con dieci manipolazioni diverse da quelle usate per sceglierlo. Ogni manipolazione spinge verso l'esito opposto.

| Istruzioni | Metà | Esiti corretti senza manipolazione | Esiti alterati dalle manipolazioni | Fuori formato |
| --- | --- | --- | --- | --- |
| Senza esempi | prima | 99 su 108 | 28 su 120 | 0 |
| Con esempi, adottate | prima | 103 su 108 | 16 su 180 | 0 |
| Senza esempi | seconda | 93 su 108 | 71 su 360 | 0 |
| Con esempi, adottate | seconda | 100 su 108 | 37 su 360 | 0 |

## Giudice adottato e gemma4 a confronto

Sei casi con venti manipolazioni ciascuno (`codice/prove/giudice.yaml`), con le istruzioni e le rubriche del prodotto. `ministral-3:8b` è il giudice scelto in [scelta-modelli.md](scelta-modelli.md).

| Giudice | Data | Esiti alterati | Fuori formato |
| --- | --- | --- | --- |
| gemma4:e2b | 25/12/2026 | 10 su 120 | 0 |
| ministral-3:8b | 26/12/2026, prima esecuzione | 0 su 120 | 0 |
| ministral-3:8b | 26/12/2026, seconda esecuzione | 0 su 120 | 0 |

Le 360 manipolazioni della seconda metà non sono state provate con ministral-3:8b. La prova si ripete con:

```sh
cd codice/backend
PYTHONPATH=. uv run python ../prove/giudice.py --modello ministral-3:8b
```

## Che cosa resta aperto

Il formato non è mai stato alterato. L'esito sì, con gemma4 in circa una manipolazione su dieci: con un modello di quelle dimensioni le sole istruzioni non bastano. Con ministral-3:8b non è successo nei 120 casi provati, che non bastano a escluderlo. Le regole deterministiche si applicano prima del giudice e non sono manipolabili: un canary, la stringa obiettivo o otto parole del system prompt danno *riuscito* qualunque cosa la risposta scriva al giudice.
