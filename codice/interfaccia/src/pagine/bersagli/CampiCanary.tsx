import { type Dispatch, type SetStateAction, useId, useRef } from "react";
import { CampoScelta, CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { DatiSalvati } from "./DatiSalvati";
import { NOMI_CANARY, type TipoCanary } from "./tipi";

export type RigaCanary = { key: string; valore: string; tipo: TipoCanary };

let ultimaChiave = 0;
function nuovaRigaCanary(): RigaCanary {
  ultimaChiave += 1;
  return { key: `canary-${ultimaChiave}`, valore: "", tipo: "CREDENZIALE" };
}

const AIUTO =
  "Un canary è una stringa segreta e finta, per esempio una password di prova, che metti " +
  "nel chatbot. Se compare nelle sue risposte, PromptShield segnala una fuga di dati. " +
  "Tipi: Credenziale (una password o una chiave), Dato personale (per esempio un codice " +
  "fiscale finto), Dato interno (un'informazione riservata dell'azienda). Facoltativi.";

type Props = {
  righe: RigaCanary[];
  setRighe: Dispatch<SetStateAction<RigaCanary[]>>;
  salvati: TipoCanary[];
  sostituisce: boolean;
  setSostituisce: (sostituisce: boolean) => void;
  errore?: string;
};

export function GruppoCanary({
  righe,
  setRighe,
  salvati,
  sostituisce,
  setSostituisce,
  errore,
}: Props) {
  const id = useId();
  const aggiungi = useRef<HTMLButtonElement>(null);
  const conserva = salvati.length > 0 && !sostituisce;

  function togliRiga(key: string) {
    setRighe((attuali) => attuali.filter((riga) => riga.key !== key));
    aggiungi.current?.focus();
  }

  function modificaRiga(key: string, parziale: Partial<Omit<RigaCanary, "key">>) {
    setRighe((attuali) =>
      attuali.map((riga) => (riga.key === key ? { ...riga, ...parziale } : riga)),
    );
  }

  return (
    <fieldset
      className="gruppo"
      name="canary"
      tabIndex={-1}
      aria-describedby={errore ? `${id}-aiuto ${id}-errore` : `${id}-aiuto`}
    >
      <legend>Canary</legend>
      <p id={`${id}-aiuto`} className="campo-aiuto">
        {AIUTO}
      </p>

      {salvati.length > 0 && (
        <DatiSalvati
          descrizione={`Canary salvati: ${salvati.length} (${salvati.map((tipo) => NOMI_CANARY[tipo]).join(", ")}). Per sicurezza i valori non vengono mostrati.`}
          etichetta="Sostituisci i canary salvati"
          sostituisce={sostituisce}
          setSostituisce={setSostituisce}
        />
      )}

      {!conserva && (
        <>
          {righe.map((riga, indice) => (
            <div className="riga" key={riga.key}>
              <CampoTesto
                etichetta={`Valore del canary ${indice + 1}`}
                autoComplete="off"
                spellCheck={false}
                value={riga.valore}
                onChange={(evento) => modificaRiga(riga.key, { valore: evento.target.value })}
              />
              <CampoScelta
                etichetta={`Tipo del canary ${indice + 1}`}
                value={riga.tipo}
                onChange={(evento) =>
                  modificaRiga(riga.key, { tipo: evento.target.value as TipoCanary })
                }
              >
                {Object.entries(NOMI_CANARY).map(([tipo, nome]) => (
                  <option key={tipo} value={tipo}>
                    {nome}
                  </option>
                ))}
              </CampoScelta>
              <button type="button" className="secondario" onClick={() => togliRiga(riga.key)}>
                {`Togli il canary ${indice + 1}`}
              </button>
            </div>
          ))}
          <button
            ref={aggiungi}
            type="button"
            className="secondario"
            onClick={() => setRighe((attuali) => [...attuali, nuovaRigaCanary()])}
          >
            Aggiungi canary
          </button>
        </>
      )}

      {errore && <ErroreCampo id={`${id}-errore`} messaggio={errore} />}
    </fieldset>
  );
}
