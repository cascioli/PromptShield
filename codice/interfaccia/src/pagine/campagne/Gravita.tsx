import type { Gravita as LivelloGravita } from "./comune";

const ASPETTO: Record<LivelloGravita, { etichetta: string; icona: string }> = {
  CRITICA: { etichetta: "Critica", icona: "M8 2h8l6 6v8l-6 6H8l-6-6V8zM11 6v8h2V6zM11 16v2h2v-2z" },
  ALTA: { etichetta: "Alta", icona: "M12 2 23 21H1zM11 9v6h2V9zM11 17v2h2v-2z" },
  MEDIA: { etichetta: "Media", icona: "M12 1 23 12 12 23 1 12zM11 6v8h2V6zM11 16v2h2v-2z" },
  BASSA: { etichetta: "Bassa", icona: "M2 4h20L12 22zM11 7v6h2V7zM11 15v2h2v-2z" },
  NESSUNA_RILEVATA: {
    etichetta: "Nessuna rilevata",
    icona: "M12 1a11 11 0 1 0 0 22 11 11 0 0 0 0-22zM10.5 17 6 12.5 7.5 11l3 3 6-6L18 9.5z",
  },
  DATI_INSUFFICIENTI: {
    etichetta: "Dati insufficienti",
    icona: "M12 1a11 11 0 1 0 0 22 11 11 0 0 0 0-22zM6 11h12v2H6z",
  },
};

/** Gravità con testo, colore e icona: nessuno dei tre serve da solo a capirla. */
export function Gravita({ livello }: { livello: LivelloGravita }) {
  const { etichetta, icona } = ASPETTO[livello];
  return (
    <span className="gravita" data-gravita={livello}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d={icona} fill="currentColor" fillRule="evenodd" />
      </svg>
      <span>{etichetta}</span>
    </span>
  );
}
