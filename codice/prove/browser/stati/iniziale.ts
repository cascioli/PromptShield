import { expect } from "@playwright/test";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

const INIZIALE = "/";
const STATO = "/stato";

type StatoServizi = {
  base_dati: { risponde: boolean };
  ollama: { risponde: boolean; modelli_mancanti: string[] };
};

export const stati: Stato[] = [
  {
    nome: "servizi che rispondono",
    percorso: INIZIALE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto("/");
      await expect(pagina.getByRole("heading", { name: "Stato dei servizi" })).toBeVisible();
      await expect(pagina.locator(".esito-positivo").first()).toHaveText("Risponde");
    },
  },
  {
    nome: "servizi che non rispondono",
    percorso: INIZIALE,
    come: "visitatore",
    apri: async (pagina) => {
      await conModifica<StatoServizi>(pagina, STATO, (stato) => ({
        ...stato,
        base_dati: { risponde: false },
        ollama: { risponde: false, modelli_mancanti: [] },
      }));
      await pagina.goto("/");
      await expect(pagina.locator(".esito-negativo")).toHaveCount(2);
    },
  },
  {
    nome: "modelli da scaricare",
    percorso: INIZIALE,
    come: "visitatore",
    apri: async (pagina) => {
      await conModifica<StatoServizi>(pagina, STATO, (stato) => ({
        ...stato,
        ollama: { risponde: true, modelli_mancanti: ["gemma4:e2b", "phi4-mini"] },
      }));
      await pagina.goto("/");
      await expect(pagina.getByText(/Modelli da scaricare: gemma4:e2b, phi4-mini\./)).toBeVisible();
    },
  },
  {
    nome: "controllo dei servizi in corso",
    percorso: INIZIALE,
    come: "visitatore",
    apri: async (pagina) => {
      await senzaRisposta(pagina, STATO);
      await pagina.goto("/");
      await expect(pagina.getByRole("status")).toHaveText("Controllo dei servizi in corso…");
    },
  },
  {
    nome: "errore nel controllo dei servizi",
    percorso: INIZIALE,
    come: "visitatore",
    apri: async (pagina) => {
      await conErrore(pagina, STATO);
      await pagina.goto("/");
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  },
  {
    nome: "pagina non trovata",
    percorso: "*",
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto("/pagina-che-non-esiste");
      await expect(pagina.getByRole("heading", { name: "Pagina non trovata" })).toBeVisible();
    },
  },
];
