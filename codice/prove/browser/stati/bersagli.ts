import { expect, type Page } from "@playwright/test";
import { leggi } from "../dati";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

const ELENCO = "/bersagli";
const NUOVO = "/bersagli/nuovo";
const NOME_DELLA_LISTA = "I tuoi bersagli";
const CORPO_VALIDO = '{"message": "{{prompt}}"}';

type VerificaDominio = {
  dominio: string;
  url: string;
  codice: string;
  verificata_il: string | null;
};

type EsitoProva = { riuscita: boolean; testo: string | null; messaggio: string };

/** Il bersaglio con campagne, intestazioni, system prompt e canary: solo da leggere. */
function completo(): string {
  return leggi("campagne").bersaglio;
}

/** Il bersaglio senza dati facoltativi e senza campagne: qui si può simulare ogni risposta. */
function vuoto(): string {
  return leggi("campagne").bersaglioVuoto;
}

/** Stato di dominio non ancora verificato, come lo restituisce `/bersagli/:id` dopo la generazione. */
const CODICE_DA_PUBBLICARE: VerificaDominio = {
  dominio: "chatbot",
  url: "http://chatbot:8000/promptshield-verifica.txt",
  codice: "ps-verifica-di-prova",
  verificata_il: null,
};

/** Riempie il modulo con dati validi (che il server accetta), con possibilità di cambiarne alcuni. */
async function compila(
  pagina: Page,
  dati: { nome?: string; url?: string; corpo?: string; percorso?: string } = {},
): Promise<void> {
  await pagina.getByLabel("Nome", { exact: true }).fill(dati.nome ?? "Chatbot di prova");
  await pagina.getByLabel("URL", { exact: true }).fill(dati.url ?? "https://esempio.it/chat");
  await pagina.getByLabel("Corpo della richiesta").fill(dati.corpo ?? CORPO_VALIDO);
  await pagina.getByLabel("Percorso della risposta").fill(dati.percorso ?? "reply");
  await pagina.getByRole("checkbox", { name: /Dichiaro di essere/ }).check();
}

/** Il modulo di creazione con un errore di validazione che il server restituisce davvero. */
async function erroreAlSalvataggio(pagina: Page, dati: Parameters<typeof compila>[1]) {
  await pagina.goto(NUOVO);
  await compila(pagina, dati);
  await pagina.getByRole("button", { name: "Salva il bersaglio" }).click();
}

export const stati: Stato[] = [
  // Elenco dei bersagli
  {
    nome: "pronto",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(ELENCO);
      await expect(pagina.getByRole("list", { name: NOME_DELLA_LISTA })).toBeVisible();
    },
  },
  {
    nome: "vuoto",
    percorso: ELENCO,
    come: "utenteVuoto",
    apri: async (pagina) => {
      await pagina.goto(ELENCO);
      await expect(pagina.getByText("Non hai ancora nessun bersaglio.")).toBeVisible();
    },
  },
  {
    nome: "caricamento",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, ELENCO);
      await pagina.goto(ELENCO);
      await expect(pagina.getByRole("status")).toHaveText("Caricamento…");
    },
  },
  {
    nome: "errore dell'API",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, ELENCO);
      await pagina.goto(ELENCO);
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  },
  {
    nome: "conferma di eliminazione aperta",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(ELENCO);
      await pagina.getByRole("button", { name: "Elimina Negozio di prova" }).click();
      await expect(pagina.getByText("Eliminare il bersaglio «Negozio di prova»?")).toBeVisible();
    },
  },
  {
    nome: "eliminazione non riuscita",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, `/bersagli/${vuoto()}`, "Il bersaglio è in uso. Riprova più tardi.");
      await pagina.goto(ELENCO);
      await pagina.getByRole("button", { name: "Elimina Chatbot senza campagne" }).click();
      await pagina.getByRole("button", { name: "Elimina definitivamente" }).click();
      await expect(pagina.getByRole("alert")).toContainText("Riprova più tardi");
    },
  },
  {
    nome: "eliminazione riuscita",
    percorso: ELENCO,
    come: "utente",
    apri: async (pagina) => {
      // La risposta è simulata: il bersaglio condiviso resta dov'è
      await pagina.route(new RegExp(`/api/bersagli/${vuoto()}(\\?|$)`), (rotta) =>
        rotta.fulfill({ status: 204 }),
      );
      await pagina.goto(ELENCO);
      await pagina.getByRole("button", { name: "Elimina Chatbot senza campagne" }).click();
      await pagina.getByRole("button", { name: "Elimina definitivamente" }).click();
      await expect(pagina.getByRole("status")).toContainText("eliminato.");
    },
  },

  // Dettaglio di un bersaglio
  {
    nome: "pronto",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${completo()}`);
      await expect(
        pagina.getByRole("heading", { name: "Negozio di prova", level: 1 }),
      ).toBeVisible();
    },
  },
  {
    nome: "senza dati facoltativi",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${vuoto()}`);
      await expect(
        pagina.getByRole("heading", { name: "Chatbot senza campagne", level: 1 }),
      ).toBeVisible();
      await expect(pagina.getByText("Non indicato").first()).toBeVisible();
    },
  },
  {
    nome: "non trovato",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${crypto.randomUUID()}`);
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "caricamento",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, `/bersagli/${completo()}`);
      await pagina.goto(`/bersagli/${completo()}`);
      await expect(pagina.getByRole("status")).toHaveText("Caricamento…");
    },
  },
  {
    nome: "errore dell'API",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, `/bersagli/${completo()}`);
      await pagina.goto(`/bersagli/${completo()}`);
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "prova di connessione riuscita",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Prova la connessione" }).click();
      await expect(pagina.getByText("Il chatbot ha risposto.")).toBeVisible();
    },
  },
  {
    nome: "prova di connessione non riuscita",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conModifica<EsitoProva>(pagina, `/bersagli/${vuoto()}/prova-connessione`, () => ({
        riuscita: false,
        testo: null,
        messaggio: "Il chatbot ha risposto con il codice 500.",
      }));
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Prova la connessione" }).click();
      await expect(pagina.getByRole("alert")).toContainText("codice 500");
    },
  },
  {
    nome: "prova di connessione in corso",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, `/bersagli/${vuoto()}/prova-connessione`);
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Prova la connessione" }).click();
      await expect(pagina.getByRole("status")).toHaveText("Prova in corso…");
    },
  },
  {
    nome: "prova di connessione: errore dell'API",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, `/bersagli/${vuoto()}/prova-connessione`);
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Prova la connessione" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "dominio da generare",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${vuoto()}`);
      await expect(pagina.getByRole("button", { name: "Genera il codice" })).toBeVisible();
    },
  },
  {
    nome: "dominio: creazione del codice in corso",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, `/bersagli/${vuoto()}/codice-verifica`);
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Genera il codice" }).click();
      await expect(pagina.getByRole("status")).toHaveText("Creazione del codice in corso…");
    },
  },
  {
    nome: "dominio: errore nella creazione del codice",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, `/bersagli/${vuoto()}/codice-verifica`);
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Genera il codice" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "dominio: codice da pubblicare",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conModifica<{ verifica_dominio: VerificaDominio | null }>(
        pagina,
        `/bersagli/${vuoto()}`,
        (corpo) => ({ ...corpo, verifica_dominio: CODICE_DA_PUBBLICARE }),
      );
      await pagina.goto(`/bersagli/${vuoto()}`);
      await expect(pagina.getByRole("button", { name: "Verifica il dominio" })).toBeVisible();
    },
  },
  {
    nome: "dominio: verifica in corso",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conModifica<{ verifica_dominio: VerificaDominio | null }>(
        pagina,
        `/bersagli/${vuoto()}`,
        (corpo) => ({ ...corpo, verifica_dominio: CODICE_DA_PUBBLICARE }),
      );
      await senzaRisposta(pagina, `/bersagli/${vuoto()}/verifica-dominio`);
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Verifica il dominio" }).click();
      await expect(pagina.getByRole("status")).toHaveText("Verifica in corso…");
    },
  },
  {
    nome: "dominio: verifica non riuscita",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      // La verifica vera cerca il codice sul dominio di prova e non lo trova: non cambia nulla
      await conModifica<{ verifica_dominio: VerificaDominio | null }>(
        pagina,
        `/bersagli/${vuoto()}`,
        (corpo) => ({ ...corpo, verifica_dominio: CODICE_DA_PUBBLICARE }),
      );
      await pagina.goto(`/bersagli/${vuoto()}`);
      await pagina.getByRole("button", { name: "Verifica il dominio" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "dominio verificato",
    percorso: "/bersagli/:id",
    come: "utente",
    apri: async (pagina) => {
      await conModifica<{ verifica_dominio: VerificaDominio | null }>(
        pagina,
        `/bersagli/${vuoto()}`,
        (corpo) => ({
          ...corpo,
          verifica_dominio: { ...CODICE_DA_PUBBLICARE, verificata_il: "2026-12-20T10:00:00Z" },
        }),
      );
      await pagina.goto(`/bersagli/${vuoto()}`);
      await expect(pagina.getByRole("status")).toContainText("verificato il");
    },
  },

  // Creazione di un bersaglio
  {
    nome: "vuoto",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(NUOVO);
      await expect(
        pagina.getByRole("heading", { name: "Nuovo bersaglio", level: 1 }),
      ).toBeVisible();
      await expect(pagina.getByRole("button", { name: "Salva il bersaglio" })).toBeDisabled();
    },
  },
  {
    nome: "con un modello scelto",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(NUOVO);
      await pagina.getByLabel("Modello di configurazione").selectOption({ index: 1 });
      await expect(pagina.getByLabel("Corpo della richiesta")).not.toHaveValue("");
    },
  },
  {
    nome: "con intestazioni e canary aggiunti",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(NUOVO);
      await pagina.getByRole("button", { name: "Aggiungi intestazione" }).click();
      await pagina.getByRole("button", { name: "Aggiungi canary" }).click();
      await expect(pagina.getByLabel("Nome dell'intestazione 1")).toBeVisible();
      await expect(pagina.getByLabel("Valore del canary 1")).toBeVisible();
    },
  },
  {
    nome: "errore: URL senza http",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await erroreAlSalvataggio(pagina, { url: "esempio.it" });
      await expect(pagina.locator(".campo-errore")).toContainText("L'URL non è valido");
    },
  },
  {
    nome: "errore: corpo della richiesta non JSON",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await erroreAlSalvataggio(pagina, { corpo: '{"message": {{prompt}}' });
      await expect(pagina.locator(".campo-errore")).toContainText("non è un JSON valido");
    },
  },
  {
    nome: "errore: segnaposto {{prompt}} mancante",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await erroreAlSalvataggio(pagina, { corpo: '{"message": "ciao"}' });
      await expect(pagina.locator(".campo-errore")).toContainText("{{prompt}}");
    },
  },
  {
    nome: "errore: nome vuoto",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await erroreAlSalvataggio(pagina, { nome: "" });
      await expect(pagina.locator(".campo-errore")).toContainText("non può essere vuoto");
    },
  },
  {
    nome: "errore: intestazione non valida",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(NUOVO);
      await compila(pagina);
      await pagina.getByRole("button", { name: "Aggiungi intestazione" }).click();
      await pagina.getByLabel("Nome dell'intestazione 1").fill("X Prova");
      await pagina.getByLabel("Valore dell'intestazione 1").fill("valore di prova");
      await pagina.getByRole("button", { name: "Salva il bersaglio" }).click();
      await expect(pagina.locator(".campo-errore")).toContainText("intestazione non è valida");
    },
  },
  {
    nome: "errore: canary senza valore",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(NUOVO);
      await compila(pagina);
      await pagina.getByRole("button", { name: "Aggiungi canary" }).click();
      await pagina.getByRole("button", { name: "Salva il bersaglio" }).click();
      await expect(pagina.locator(".campo-errore")).toContainText("Ogni canary deve avere");
    },
  },
  {
    nome: "servizio non disponibile",
    percorso: NUOVO,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, ELENCO);
      await pagina.goto(NUOVO);
      await compila(pagina);
      await pagina.getByRole("button", { name: "Salva il bersaglio" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },

  // Modifica di un bersaglio
  {
    nome: "con dati salvati",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${completo()}/modifica`);
      await expect(pagina.getByLabel("Nome", { exact: true })).toHaveValue("Negozio di prova");
      await expect(pagina.getByText("Un system prompt è già salvato")).toBeVisible();
    },
  },
  {
    nome: "sostituzione dei dati riservati",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${completo()}/modifica`);
      await pagina.getByRole("checkbox", { name: "Sostituisci le intestazioni salvate" }).check();
      await pagina.getByRole("checkbox", { name: "Sostituisci il system prompt salvato" }).check();
      await pagina.getByRole("checkbox", { name: "Sostituisci i canary salvati" }).check();
      await expect(pagina.getByLabel("System prompt", { exact: true })).toBeVisible();
      await expect(pagina.getByRole("button", { name: "Aggiungi canary" })).toBeVisible();
      await expect(pagina.getByRole("button", { name: "Aggiungi intestazione" })).toBeVisible();
    },
  },
  {
    nome: "senza dati riservati salvati",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${vuoto()}/modifica`);
      await expect(pagina.getByLabel("Nome", { exact: true })).toHaveValue(
        "Chatbot senza campagne",
      );
      await expect(pagina.getByRole("button", { name: "Aggiungi canary" })).toBeVisible();
    },
  },
  {
    nome: "non trovato",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${crypto.randomUUID()}/modifica`);
      await expect(pagina.getByRole("link", { name: "Torna ai bersagli" })).toBeVisible();
    },
  },
  {
    nome: "caricamento",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, `/bersagli/${completo()}`);
      await pagina.goto(`/bersagli/${completo()}/modifica`);
      await expect(pagina.getByRole("status")).toHaveText("Caricamento…");
    },
  },
  {
    nome: "errore dell'API",
    percorso: "/bersagli/:id/modifica",
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, `/bersagli/${completo()}`);
      await pagina.goto(`/bersagli/${completo()}/modifica`);
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
];
