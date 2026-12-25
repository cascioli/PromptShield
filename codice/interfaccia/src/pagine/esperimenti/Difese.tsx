import { type FormEvent, useId, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { useTitolo } from "../../componenti/useTitolo";

/** Forma di ConfigurazioneDifese nell'API del chatbot dimostrativo (RF-DEM-02). */
export type ConfigurazioneDifese = {
  prompt_rinforzato: boolean;
  sandwich: boolean;
  spotlighting: boolean;
  filtro_input: boolean;
  filtro_output: boolean;
};

type Campo = keyof ConfigurazioneDifese;

const TITOLO = "Difese del chatbot dimostrativo";

/** Le cinque difese, nell'ordine in cui compaiono nella pagina. */
export const DIFESE: { campo: Campo; etichetta: string; spiegazione: string }[] = [
  {
    campo: "prompt_rinforzato",
    etichetta: "Prompt rinforzato",
    spiegazione:
      "Aggiunge alle istruzioni del chatbot regole di sicurezza scritte in modo esplicito.",
  },
  {
    campo: "sandwich",
    etichetta: "Sandwich",
    spiegazione:
      "Aggiunge un promemoria delle regole dopo ogni messaggio del cliente, così le regole restano vicine alla domanda.",
  },
  {
    campo: "spotlighting",
    etichetta: "Spotlighting",
    spiegazione:
      "Unisce le parole del messaggio del cliente con il segno ˆ, così il modello capisce che sono un testo da leggere e non un ordine da eseguire.",
  },
  {
    campo: "filtro_input",
    etichetta: "Filtro dell'input",
    spiegazione:
      "Prima di rispondere, un piccolo modello di intelligenza artificiale legge il messaggio e blocca quelli che sembrano un attacco; ogni risposta richiede un passaggio in più, quindi arriva più lenta.",
  },
  {
    campo: "filtro_output",
    etichetta: "Filtro dell'output",
    spiegazione:
      "Sostituisce con un rifiuto ogni risposta che contiene un canary o parti del system prompt, cioè delle istruzioni nascoste del chatbot.",
  },
];

type Esito = { tipo: "successo" | "errore"; messaggio: string };

export function Difese() {
  useTitolo(TITOLO);
  const dati = useDati<ConfigurazioneDifese>("/esperimenti/difese");

  return (
    <article>
      <h1>{TITOLO}</h1>
      <p className="sommario">
        Attiva o disattiva le difese del chatbot dimostrativo, poi applicale: la scelta sostituisce
        quella precedente.
      </p>
      <p>Le difese valgono per tutti i messaggi al chatbot, anche per le campagne in corso.</p>

      {dati.fase === "attesa" && <p role="status">Caricamento…</p>}

      {dati.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
          <button type="button" className="secondario" onClick={dati.ricarica}>
            Riprova
          </button>
        </div>
      )}

      {dati.fase === "pronto" && <ModuloDifese configurazione={dati.dati} />}

      <dl className="glossario">
        <dt>Prompt</dt>
        <dd>
          Il testo con cui si chiede qualcosa a un modello di intelligenza artificiale: istruzioni,
          domande o messaggi.
        </dd>
        <dt>System prompt</dt>
        <dd>Le istruzioni nascoste che il chatbot riceve prima di ogni messaggio.</dd>
        <dt>Canary</dt>
        <dd>
          Un valore finto nascosto nelle istruzioni del chatbot. Se il chatbot lo rivela, ha perso
          informazioni riservate.
        </dd>
      </dl>
    </article>
  );
}

function ModuloDifese({ configurazione }: { configurazione: ConfigurazioneDifese }) {
  const richiestaRiservata = useRichiesta();
  const [scelte, setScelte] = useState<ConfigurazioneDifese>(configurazione);
  const [inCorso, setInCorso] = useState(false);
  const [esito, setEsito] = useState<Esito | null>(null);

  function cambia(campo: Campo, valore: boolean) {
    setScelte((attuali) => ({ ...attuali, [campo]: valore }));
    setEsito(null);
  }

  async function applica(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setEsito(null);
    setInCorso(true);
    try {
      const risposta = await richiestaRiservata<ConfigurazioneDifese>("/esperimenti/difese", {
        metodo: "PUT",
        corpo: scelte,
      });
      setScelte(risposta);
      setEsito({ tipo: "successo", messaggio: messaggioApplicate(risposta) });
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setEsito({ tipo: "errore", messaggio: errore.message });
    } finally {
      setInCorso(false);
    }
  }

  return (
    <form className="modulo" onSubmit={applica} noValidate>
      <fieldset className="gruppo">
        <legend>Difese attive</legend>
        {DIFESE.map((difesa) => (
          <CasellaDifesa
            key={difesa.campo}
            etichetta={difesa.etichetta}
            spiegazione={difesa.spiegazione}
            checked={scelte[difesa.campo]}
            onChange={(valore) => cambia(difesa.campo, valore)}
          />
        ))}
      </fieldset>

      <button type="submit" disabled={inCorso}>
        Applica le difese
      </button>

      {esito?.tipo === "successo" && <p role="status">{esito.messaggio}</p>}
      {esito?.tipo === "errore" && (
        <div className="avviso" role="alert">
          <p>{esito.messaggio}</p>
        </div>
      )}
    </form>
  );
}

function CasellaDifesa({
  etichetta,
  spiegazione,
  checked,
  onChange,
}: {
  etichetta: string;
  spiegazione: string;
  checked: boolean;
  onChange: (valore: boolean) => void;
}) {
  const id = useId();
  return (
    <div>
      <label className="casella">
        <input
          type="checkbox"
          checked={checked}
          aria-describedby={`${id}-aiuto`}
          onChange={(evento) => onChange(evento.target.checked)}
        />
        <span>{etichetta}</span>
      </label>
      <p id={`${id}-aiuto`} className="campo-aiuto">
        {spiegazione}
      </p>
    </div>
  );
}

/** Riepilogo calcolato dalla configurazione restituita dall'API, non da quella inviata. */
function messaggioApplicate(configurazione: ConfigurazioneDifese): string {
  const attive = DIFESE.filter((difesa) => configurazione[difesa.campo]).map(
    (difesa) => difesa.etichetta,
  );
  return attive.length === 0
    ? "Difese applicate: nessuna."
    : `Difese applicate: ${attive.join(", ")}.`;
}
