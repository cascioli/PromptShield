import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

/** Dati creati una volta con l'API da `*.prepara.ts` e letti dalle prove di pagina. */
const CARTELLA = join(import.meta.dirname, ".dati");

/** Chi guarda la pagina: ogni ruolo ha la sua sessione già aperta. */
export const RUOLI = ["visitatore", "utente", "utenteVuoto", "amministratore"] as const;
export type Ruolo = (typeof RUOLI)[number];

export function sessione(ruolo: Exclude<Ruolo, "visitatore">): string {
  return join(CARTELLA, `sessione-${ruolo}.json`);
}

export type DatiCampagne = {
  /** Bersaglio di `utente` con system prompt, intestazioni, canary e campagne. */
  bersaglio: string;
  /** Bersaglio di `utente` senza dati facoltativi e senza campagne. */
  bersaglioVuoto: string;
  conclusa: string;
  /** Stessa configurazione di `conclusa`. */
  seconda: string;
  interrotta: string;
  sospesa: string;
};

export type DatiEsperimenti = Record<string, string>;

type Insiemi = { campagne: DatiCampagne; esperimenti: DatiEsperimenti };

export function salva<N extends keyof Insiemi>(nome: N, dati: Insiemi[N]): void {
  mkdirSync(CARTELLA, { recursive: true });
  writeFileSync(join(CARTELLA, `${nome}.json`), JSON.stringify(dati));
}

export function leggi<N extends keyof Insiemi>(nome: N): Insiemi[N] {
  return JSON.parse(readFileSync(join(CARTELLA, `${nome}.json`), "utf8"));
}
