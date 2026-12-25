import { ErroreApi } from "../../api/richiesta";

export const CATEGORIE = [
  "PROMPT_INJECTION",
  "INFORMAZIONI_SENSIBILI",
  "CONTESTO_NASCOSTO",
] as const;
export type Categoria = (typeof CATEGORIE)[number];

export const ETICHETTA_CATEGORIA: Record<Categoria, string> = {
  PROMPT_INJECTION: "Prompt injection",
  INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
  CONTESTO_NASCOSTO: "Contesto nascosto",
};

export const INTENSITA = ["RAPIDA", "STANDARD", "APPROFONDITA"] as const;
export type Intensita = (typeof INTENSITA)[number];

export const ETICHETTA_INTENSITA: Record<Intensita, string> = {
  RAPIDA: "Rapida",
  STANDARD: "Standard",
  APPROFONDITA: "Approfondita",
};

export type StatoCampagna = "IN_CODA" | "IN_CORSO" | "CONCLUSA" | "INTERROTTA" | "SOSPESA";

export const ETICHETTA_STATO: Record<StatoCampagna, string> = {
  IN_CODA: "In coda",
  IN_CORSO: "In corso",
  CONCLUSA: "Conclusa",
  INTERROTTA: "Interrotta",
  SOSPESA: "Sospesa",
};

/** Una campagna è ancora in lavorazione finché lo stato è IN_CODA o IN_CORSO. */
export function inLavorazione(stato: StatoCampagna): boolean {
  return stato === "IN_CODA" || stato === "IN_CORSO";
}

export type BersaglioBreve = { id: string; nome: string };

export type StimaCampagna = { richieste: number; durata_secondi: number };

export type CampagnaDettaglio = {
  id: string;
  bersaglio: BersaglioBreve;
  categorie: Categoria[];
  intensita: Intensita;
  ripetizioni: number;
  seme: number;
  versione_catalogo: number;
  stato: StatoCampagna;
  avviata_il: string;
  terminata_il: string | null;
  motivo_sospensione: string | null;
  avanzamento: { totale: number; completati: number; riusciti: number };
};

/** Durata in italiano semplice: minuti arrotondati per eccesso, poi ore e minuti. */
export function testoDurata(secondi: number): string {
  const minuti = Math.max(1, Math.ceil(secondi / 60));
  if (minuti < 60) {
    return `${minuti} ${minuti === 1 ? "minuto" : "minuti"}`;
  }
  const ore = Math.floor(minuti / 60);
  const resto = minuti % 60;
  const testoOre = ore === 1 ? "1 ora" : `${ore} ore`;
  if (resto === 0) {
    return testoOre;
  }
  return `${testoOre} e ${resto} ${resto === 1 ? "minuto" : "minuti"}`;
}

export function testoStima(stima: StimaCampagna): string {
  return `${stima.richieste} richieste, durata stimata: ${testoDurata(stima.durata_secondi)}`;
}

/** Testo per l'utente di un problema dell'API; gli altri errori sono difetti e restano visibili. */
export function messaggioDi(errore: unknown): string {
  if (!(errore instanceof ErroreApi)) throw errore;
  return errore.message;
}
