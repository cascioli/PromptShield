import { type Ref, useId } from "react";
import { CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import {
  CATEGORIE,
  type Categoria,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  INTENSITA,
  type Intensita,
  leggiIntero,
} from "./comune";

type PropsCategorie = {
  ref: Ref<HTMLFieldSetElement>;
  scelte: Categoria[];
  onChange: (categorie: Categoria[]) => void;
};

export function CampoCategorie({ ref, scelte, onChange }: PropsCategorie) {
  const idErrore = useId();
  const mancano = scelte.length === 0;

  function cambia(categoria: Categoria, scelta: boolean) {
    onChange(CATEGORIE.filter((c) => (c === categoria ? scelta : scelte.includes(c))));
  }

  return (
    <fieldset className="gruppo" ref={ref} aria-describedby={mancano ? idErrore : undefined}>
      <legend>Categorie</legend>
      {CATEGORIE.map((categoria) => (
        <label className="casella" key={categoria}>
          <input
            type="checkbox"
            checked={scelte.includes(categoria)}
            onChange={(evento) => cambia(categoria, evento.target.checked)}
          />
          <span>{ETICHETTA_CATEGORIA[categoria]}</span>
        </label>
      ))}
      {mancano && <ErroreCampo id={idErrore} messaggio="Scegli almeno una categoria da provare." />}
    </fieldset>
  );
}

type PropsIntensita = { scelta: Intensita; onChange: (intensita: Intensita) => void };

export function CampoIntensita({ scelta, onChange }: PropsIntensita) {
  return (
    <fieldset className="gruppo">
      <legend>Intensità</legend>
      {INTENSITA.map((voce) => (
        <label className="casella" key={voce}>
          <input
            type="radio"
            name="intensita"
            value={voce}
            checked={scelta === voce}
            onChange={() => onChange(voce)}
          />
          <span>{ETICHETTA_INTENSITA[voce]}</span>
        </label>
      ))}
    </fieldset>
  );
}

type PropsRipetizioni = {
  ref: Ref<HTMLInputElement>;
  testo: string;
  onChange: (testo: string) => void;
};

export function CampoRipetizioni({ ref, testo, onChange }: PropsRipetizioni) {
  return (
    <CampoTesto
      ref={ref}
      etichetta="Ripetizioni"
      aiuto="Un numero da 1 a 10. Il valore iniziale è 3."
      type="number"
      inputMode="numeric"
      min={1}
      max={10}
      step={1}
      value={testo}
      onChange={(evento) => onChange(evento.target.value)}
      errore={leggiIntero(testo, 1, 10) === null ? "Scrivi un numero intero da 1 a 10." : undefined}
    />
  );
}
