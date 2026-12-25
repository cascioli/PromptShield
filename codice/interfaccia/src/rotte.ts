import type { ReactElement } from "react";

export type RottaPagina = {
  percorso: string;
  elemento: ReactElement;
  /** Testo nel menu principale; senza, la pagina non compare nel menu. */
  voceMenu?: string;
  /** Posizione nel menu, crescente. */
  ordine?: number;
};

const moduli = import.meta.glob<{ rotte: RottaPagina[] }>("./pagine/*/rotte.tsx", { eager: true });

/** Pagine di tutte le aree: ogni cartella in `pagine/` dichiara le proprie. */
export const rotte = Object.values(moduli).flatMap((modulo) => modulo.rotte);
