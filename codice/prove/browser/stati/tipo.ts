import type { Page } from "@playwright/test";
import type { Ruolo } from "../dati";

/** Una pagina dell'interfaccia in uno stato preciso: da qui partono tutti i controlli. */
export type Stato = {
  /** Lo stato a parole, per esempio "elenco vuoto" o "errore sull'URL". */
  nome: string;
  /** Il percorso come è scritto in `rotte.tsx`, per esempio "/campagne/:id/report". */
  percorso: string;
  come: Ruolo;
  /** Apre la pagina, la porta nello stato e aspetta che si veda. */
  apri: (pagina: Page) => Promise<void>;
};
