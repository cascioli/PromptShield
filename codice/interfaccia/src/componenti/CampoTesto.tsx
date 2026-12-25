import { type ComponentProps, useId } from "react";

type Props = ComponentProps<"input"> & {
  etichetta: string;
  aiuto?: string;
  errore?: string;
};

export function CampoTesto({ etichetta, aiuto, errore, id, ...props }: Props) {
  const generato = useId();
  const idCampo = id ?? generato;
  const idAiuto = `${idCampo}-aiuto`;
  const idErrore = `${idCampo}-errore`;
  const descrizione = [aiuto && idAiuto, errore && idErrore].filter(Boolean).join(" ");

  return (
    <div className="campo">
      <label htmlFor={idCampo}>{etichetta}</label>
      {aiuto && (
        <p id={idAiuto} className="campo-aiuto">
          {aiuto}
        </p>
      )}
      <input
        {...props}
        id={idCampo}
        aria-invalid={errore ? true : undefined}
        aria-describedby={descrizione || undefined}
      />
      {errore && <ErroreCampo id={idErrore} messaggio={errore} />}
    </div>
  );
}

/** Messaggio di errore accanto al campo: la parola "Errore" lo rende leggibile anche senza colore. */
export function ErroreCampo({ id, messaggio }: { id: string; messaggio: string }) {
  return (
    <p id={id} className="campo-errore">
      <span>Errore: </span>
      {messaggio}
    </p>
  );
}
