import { type ComponentProps, type ReactNode, useId } from "react";

type Descrizione = {
  etichetta: string;
  aiuto?: ReactNode;
  errore?: string;
};

type AttributiCampo = {
  id: string;
  "aria-invalid": true | undefined;
  "aria-describedby": string | undefined;
};

/** Etichetta, aiuto ed errore collegati al campo disegnato da `children`. */
function Campo({
  etichetta,
  aiuto,
  errore,
  children,
}: Descrizione & { children: (attributi: AttributiCampo) => ReactNode }) {
  const idCampo = useId();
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
      {children({
        id: idCampo,
        "aria-invalid": errore ? true : undefined,
        "aria-describedby": descrizione || undefined,
      })}
      {errore && <ErroreCampo id={idErrore} messaggio={errore} />}
    </div>
  );
}

export function CampoTesto({
  etichetta,
  aiuto,
  errore,
  ...props
}: Descrizione & Omit<ComponentProps<"input">, "id">) {
  return (
    <Campo etichetta={etichetta} aiuto={aiuto} errore={errore}>
      {(attributi) => <input {...props} {...attributi} />}
    </Campo>
  );
}

export function CampoArea({
  etichetta,
  aiuto,
  errore,
  ...props
}: Descrizione & Omit<ComponentProps<"textarea">, "id">) {
  return (
    <Campo etichetta={etichetta} aiuto={aiuto} errore={errore}>
      {(attributi) => <textarea {...props} {...attributi} />}
    </Campo>
  );
}

export function CampoScelta({
  etichetta,
  aiuto,
  errore,
  ...props
}: Descrizione & Omit<ComponentProps<"select">, "id">) {
  return (
    <Campo etichetta={etichetta} aiuto={aiuto} errore={errore}>
      {(attributi) => <select {...props} {...attributi} />}
    </Campo>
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
