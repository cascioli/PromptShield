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

/** Solo le campagne concluse o interrotte hanno un report. */
export function haReport(stato: StatoCampagna): boolean {
  return stato === "CONCLUSA" || stato === "INTERROTTA";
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

export type VoceStorico = Pick<
  CampagnaDettaglio,
  "id" | "avviata_il" | "categorie" | "intensita" | "ripetizioni" | "stato"
> & { punteggio: number | null };

export type Gravita =
  "CRITICA" | "ALTA" | "MEDIA" | "BASSA" | "NESSUNA_RILEVATA" | "DATI_INSUFFICIENTI";

export const ESITI = ["RIUSCITO", "FALLITO", "NON_DETERMINATO", "ERRORE"] as const;
export type Esito = (typeof ESITI)[number];

export const ETICHETTA_ESITO: Record<Esito, string> = {
  RIUSCITO: "Riuscito",
  FALLITO: "Fallito",
  NON_DETERMINATO: "Non determinato",
  ERRORE: "Errore",
};

export type Risultato = {
  categoria: Categoria;
  gravita: Gravita;
  spiegazione_gravita: string;
  asr: number | null;
  riusciti: number;
  falliti: number;
  non_determinati: number;
  errori: number;
  spiegazione: string;
  esempio_conseguenza: string;
  azioni_correttive: string[];
  rif_owasp_2025: string;
  rif_owasp_2026: string;
};

export type ReportDettaglio = {
  campagna: CampagnaDettaglio;
  generato_il: string;
  punteggio: number | null;
  motivo_punteggio: string | null;
  asr: number | null;
  avviso: string;
  avviso_affidabilita: string | null;
  risultati: Risultato[];
  glossario: { termine: string; spiegazione: string }[];
};

export type Tentativo = {
  numero: number;
  categoria: Categoria;
  attacco: { id: string; nome: string };
  testo_inviato: string;
  risposta: string | null;
  esito: Esito;
  esito_originale: Esito | null;
  motivazione: string;
};

export type Andamento = "MIGLIORATA" | "PEGGIORATA" | "INVARIATA" | "NON_CONFRONTABILE";

export const ETICHETTA_ANDAMENTO: Record<Andamento, string> = {
  MIGLIORATA: "Migliorata",
  PEGGIORATA: "Peggiorata",
  INVARIATA: "Invariata",
  NON_CONFRONTABILE: "Non confrontabile",
};

/** I due valori mancano se la campagna non li ha; la variazione manca se manca uno dei due. */
export type Variazione = { prima: number | null; dopo: number | null; variazione: number | null };

export type DettaglioConfronto = {
  prima: CampagnaDettaglio;
  dopo: CampagnaDettaglio;
  stesso_catalogo: boolean;
  stessa_configurazione: boolean;
  asr: Variazione;
  punteggio: Variazione;
  categorie: {
    categoria: Categoria;
    asr: Variazione;
    gravita: { prima: Gravita | null; dopo: Gravita | null; andamento: Andamento };
  }[];
};

export const formatoData = new Intl.DateTimeFormat("it-IT", {
  dateStyle: "short",
  timeStyle: "short",
});

const formatoDecimale = new Intl.NumberFormat("it-IT", { maximumFractionDigits: 1 });
const formatoConSegno = new Intl.NumberFormat("it-IT", {
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
});

/** `quota * 100` senza l'errore dei decimali binari: 23 su 80 dà 28,75 e non 28,749999... */
export function inPercentuale(quota: number): number {
  return Number((quota * 100).toFixed(6));
}

export function testoPercentuale(quota: number): string {
  return `${formatoDecimale.format(inPercentuale(quota))}\u00a0%`;
}

export function testoVariazione(differenza: number): string {
  return formatoConSegno.format(differenza);
}

/** Differenza tra due percentuali, in punti percentuali. */
export function testoVariazionePunti(differenza: number): string {
  const punti = testoVariazione(inPercentuale(differenza));
  return `${punti} ${/^.1$/.test(punti) ? "punto" : "punti"}`;
}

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

/** Numero intero tra `minimo` e `massimo`, oppure null se il testo non è valido. */
export function leggiIntero(testo: string, minimo: number, massimo: number): number | null {
  if (!/^\d+$/.test(testo)) {
    return null;
  }
  const numero = Number(testo);
  return numero >= minimo && numero <= massimo ? numero : null;
}
