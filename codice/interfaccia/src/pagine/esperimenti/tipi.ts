import type { Categoria } from "../campagne/comune";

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
