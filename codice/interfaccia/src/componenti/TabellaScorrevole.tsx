import type { ReactNode } from "react";

/**
 * Riquadro di una tabella che su schermi stretti può scorrere in orizzontale.
 * Riceve il fuoco, altrimenti la tastiera non potrebbe farlo scorrere; `nome` lo annuncia ai lettori
 * di schermo.
 */
export function TabellaScorrevole({ nome, children }: { nome: string; children: ReactNode }) {
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: senza fuoco la tastiera non potrebbe farlo scorrere
    <section className="tabella-scorrevole" aria-label={nome} tabIndex={0}>
      {children}
    </section>
  );
}
