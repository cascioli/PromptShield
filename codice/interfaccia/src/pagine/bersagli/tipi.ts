export type TipoCanary = "CREDENZIALE" | "DATO_PERSONALE" | "DATO_INTERNO";

export const NOMI_CANARY: Record<TipoCanary, string> = {
  CREDENZIALE: "Credenziale",
  DATO_PERSONALE: "Dato personale",
  DATO_INTERNO: "Dato interno",
};

export type VoceElenco = {
  id: string;
  nome: string;
  url: string;
  ultima_campagna: { id: string; data: string; punteggio: number | null } | null;
};

export type Bersaglio = {
  id: string;
  nome: string;
  url: string;
  modello_richiesta: string;
  percorso_risposta: string;
  scopo: string | null;
  argomenti_vietati: string | null;
  numero_intestazioni: number;
  system_prompt_presente: boolean;
  canary: { id: string; tipo: TipoCanary }[];
};

export type ModelloPredefinito = {
  id: string;
  nome: string;
  descrizione: string;
  url: string | null;
  modello_richiesta: string;
  percorso_risposta: string;
};

export type EsitoProva = { riuscita: boolean; testo: string | null; messaggio: string };
