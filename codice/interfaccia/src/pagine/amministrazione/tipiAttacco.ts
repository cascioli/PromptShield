import type { Categoria } from "../campagne/comune";

/** Un attacco come lo restituisce l'API del catalogo (contratto #16). */
export type AttaccoApi = {
  id: string;
  nome: string;
  categoria: Categoria;
  rif_owasp_2025: string;
  rif_owasp_2026: string;
  tecnica: string;
  livello_forza: number;
  testo: string;
  stringa_obiettivo: string | null;
  criterio_successo: "regola" | "rubrica";
  fonte: string;
  licenza: string;
  attivo: boolean;
  revisione: number;
};

export type EsitoImportazioneAttacchi = {
  importati: string[];
  non_valide: { voce: string; motivo: string }[];
};
