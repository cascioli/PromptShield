type Props = {
  descrizione: string;
  etichetta: string;
  sostituisce: boolean;
  setSostituisce: (sostituisce: boolean) => void;
};

/** Dati riservati già salvati: l'API non li restituisce, si possono solo conservare o sostituire. */
export function DatiSalvati({ descrizione, etichetta, sostituisce, setSostituisce }: Props) {
  return (
    <div>
      <p className="campo-aiuto">{descrizione}</p>
      <label className="casella">
        <input
          type="checkbox"
          checked={sostituisce}
          onChange={(evento) => setSostituisce(evento.target.checked)}
        />
        <span>{etichetta}</span>
      </label>
      {sostituisce && (
        <p className="campo-aiuto">Se salvi senza scrivere nulla, i dati salvati vengono tolti.</p>
      )}
    </div>
  );
}
