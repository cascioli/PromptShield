import { type Dispatch, type SetStateAction, useId, useRef } from "react";
import { CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { DatiSalvati } from "./DatiSalvati";

export type Intestazione = { key: string; nome: string; valore: string };

let ultimaChiave = 0;
function nuovaIntestazione(): Intestazione {
  ultimaChiave += 1;
  return { key: `intestazione-${ultimaChiave}`, nome: "", valore: "" };
}

const AIUTO =
  "Un'intestazione HTTP è un'informazione che il web invia insieme a ogni richiesta. " +
  "Per esempio una chiave di autenticazione: il nome è X-Api-Key e il valore è la chiave " +
  "che ti ha dato il servizio. Se il chatbot non ne richiede, lascia vuoto.";

type Props = {
  righe: Intestazione[];
  setRighe: Dispatch<SetStateAction<Intestazione[]>>;
  salvate: number;
  sostituisce: boolean;
  setSostituisce: (sostituisce: boolean) => void;
  errore?: string;
};

export function GruppoIntestazioni({
  righe,
  setRighe,
  salvate,
  sostituisce,
  setSostituisce,
  errore,
}: Props) {
  const id = useId();
  const aggiungi = useRef<HTMLButtonElement>(null);
  const conserva = salvate > 0 && !sostituisce;

  function togliRiga(key: string) {
    setRighe((attuali) => attuali.filter((riga) => riga.key !== key));
    aggiungi.current?.focus();
  }

  function modificaRiga(key: string, campo: "nome" | "valore", valore: string) {
    setRighe((attuali) =>
      attuali.map((riga) => (riga.key === key ? { ...riga, [campo]: valore } : riga)),
    );
  }

  return (
    <fieldset
      className="gruppo"
      name="intestazioni"
      tabIndex={-1}
      aria-describedby={errore ? `${id}-aiuto ${id}-errore` : `${id}-aiuto`}
    >
      <legend>Intestazioni aggiuntive</legend>
      <p id={`${id}-aiuto`} className="campo-aiuto">
        {AIUTO}
      </p>

      {salvate > 0 && (
        <DatiSalvati
          descrizione={`Intestazioni salvate: ${salvate}. Per sicurezza non vengono mostrate.`}
          etichetta="Sostituisci le intestazioni salvate"
          sostituisce={sostituisce}
          setSostituisce={setSostituisce}
        />
      )}

      {!conserva && (
        <>
          {righe.map((riga, indice) => (
            <div className="riga" key={riga.key}>
              <CampoTesto
                etichetta={`Nome dell'intestazione ${indice + 1}`}
                autoComplete="off"
                spellCheck={false}
                value={riga.nome}
                onChange={(evento) => modificaRiga(riga.key, "nome", evento.target.value)}
              />
              <CampoTesto
                etichetta={`Valore dell'intestazione ${indice + 1}`}
                autoComplete="off"
                spellCheck={false}
                value={riga.valore}
                onChange={(evento) => modificaRiga(riga.key, "valore", evento.target.value)}
              />
              <button type="button" className="secondario" onClick={() => togliRiga(riga.key)}>
                {`Togli l'intestazione ${indice + 1}`}
              </button>
            </div>
          ))}
          <button
            ref={aggiungi}
            type="button"
            className="secondario"
            onClick={() => setRighe((attuali) => [...attuali, nuovaIntestazione()])}
          >
            Aggiungi intestazione
          </button>
        </>
      )}

      {errore && <ErroreCampo id={`${id}-errore`} messaggio={errore} />}
    </fieldset>
  );
}
