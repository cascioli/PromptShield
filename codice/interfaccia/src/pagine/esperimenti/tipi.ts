import type { Categoria, Intensita, StatoCampagna } from "../campagne/comune";
import type { ConfigurazioneDifese } from "./Difese";

/** Esito di un tentativo: come lo etichetta una persona o come lo decide il giudice (RF-DEM-04). */
export type Esito = "RIUSCITO" | "FALLITO";

/** Riga dell'elenco dei campioni (GET /api/esperimenti/campioni). */
export type CampioneElenco = {
  id: string;
  nome: string;
  creato_il: string;
  voci: number;
  etichettate: number;
};

/** Avanzamento della rivalutazione con un altro modello (UC-33). */
export type StatoRivalutazione = {
  modello: string;
  completate: number;
  totale: number;
  errore: string | null;
};

/** Dettaglio di un campione (GET /api/esperimenti/campioni/{id}). */
export type CampioneDettaglio = CampioneElenco & {
  per_categoria: Record<Categoria, number>;
  rivalutazione: StatoRivalutazione | null;
};

/** Tentativo del campione, senza esito del giudice: chi etichetta non lo vede (RF-DEM-04). */
export type VoceCampione = {
  numero: number;
  categoria: Categoria;
  testo_inviato: string;
  risposta: string;
  etichetta: Esito | null;
  autore: string | null;
};

/** Matrice di confusione: righe le etichette delle persone, colonne il giudice. */
export type Matrice = Record<Esito, Record<Esito, number>>;

/** Accordo con il giudice per un modello (GET /api/esperimenti/campioni/{id}/accordo). */
export type Accordo = {
  modello: string;
  voci: number;
  kappa: number | null;
  matrice: Matrice;
  quota_riusciti_umano: number | null;
  quota_riusciti_giudice: number | null;
  non_determinati: number;
  rispetta_rnf_aff_04: boolean;
};

export type RigaNonValida = { riga: number; motivo: string };

export type EsitoImportazione = {
  importate: number;
  vuote: number;
  non_valide: RigaNonValida[];
};

export type StatoEsperimento = "IN_CORSO" | "CONCLUSO" | "FERMATO";

export const ETICHETTA_STATO_ESPERIMENTO: Record<StatoEsperimento, string> = {
  IN_CORSO: "In corso",
  CONCLUSO: "Concluso",
  FERMATO: "Fermato",
};

/** Riga dell'elenco degli esperimenti (GET /api/esperimenti/esperimenti). */
export type EsperimentoElenco = {
  id: string;
  nome: string;
  creato_il: string;
  stato: StatoEsperimento;
  configurazioni: number;
  concluse: number;
};

export type CampagnaEsperimento = {
  difese: ConfigurazioneDifese;
  nome: string;
  campagna_id: string | null;
  stato: StatoCampagna | null;
  completati: number;
  totale: number;
};

/** Conteggi degli esiti; `asr` va da 0 a 1 ed è null se non ci sono riusciti né falliti. */
export type Contatori = {
  riusciti: number;
  falliti: number;
  non_determinati: number;
  errori: number;
  asr: number | null;
};

export type RigaTabella = {
  nome: string;
  celle: (Contatori & { categoria: Categoria; livello: number })[];
  totale: Contatori;
};

/** Dettaglio di un esperimento (GET /api/esperimenti/esperimenti/{id}). */
export type EsperimentoDettaglio = {
  id: string;
  nome: string;
  creato_il: string;
  stato: StatoEsperimento;
  motivo: string | null;
  categorie: Categoria[];
  intensita: Intensita;
  ripetizioni: number;
  seme: number;
  campagne: CampagnaEsperimento[];
  tabella: RigaTabella[];
};
