import { expect, type Page } from "@playwright/test";
import { creaUtente, nuovaEmail, PASSWORD } from "../aiuti";
import { AMMINISTRATORE } from "../ambiente";
import { conErrore, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

const ACCESSO = "/accesso";
const REGISTRAZIONE = "/registrazione";
const RECUPERO = "/recupera-password";
const REIMPOSTAZIONE = "/reimposta-password";
const ACCOUNT = "/account";
const TOKEN = "#token=token-di-prova-non-valido";

/** Un utente nuovo: le prove che sbagliano la password non toccano l'utente condiviso. */
async function conUtenteNuovo(pagina: Page): Promise<void> {
  await creaUtente(pagina.request);
}

/** Compila il modulo di registrazione con un'email e una password dati, e accetta i termini. */
async function compilaRegistrazione(
  pagina: Page,
  email: string,
  password: string = PASSWORD,
): Promise<void> {
  await pagina.goto(REGISTRAZIONE);
  await pagina.getByLabel("Email").fill(email);
  await pagina.getByLabel("Password").fill(password);
  await pagina.getByRole("checkbox").check();
  await pagina.getByRole("button", { name: "Crea account" }).click();
}

export const stati: Stato[] = [
  {
    nome: "vuoto",
    percorso: ACCESSO,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(ACCESSO);
      await expect(pagina.getByRole("heading", { name: "Accedi", level: 1 })).toBeVisible();
    },
  },
  {
    nome: "credenziali errate",
    percorso: ACCESSO,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(ACCESSO);
      await pagina.getByLabel("Email").fill(nuovaEmail());
      await pagina.getByLabel("Password").fill(PASSWORD);
      await pagina.getByRole("button", { name: "Accedi" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "pagina riservata aperta senza accesso",
    percorso: "/bersagli",
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto("/bersagli");
      await expect(pagina.getByRole("heading", { name: "Accedi", level: 1 })).toBeVisible();
    },
  },
  {
    nome: "sessione in verifica",
    percorso: "/bersagli",
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, "/account/corrente");
      await pagina.goto("/bersagli");
      await expect(pagina.getByRole("status")).toHaveText("Caricamento…");
    },
  },
  {
    nome: "vuoto",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(REGISTRAZIONE);
      await expect(pagina.getByRole("heading", { name: "Registrati", level: 1 })).toBeVisible();
    },
  },
  {
    nome: "termini non accettati",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(REGISTRAZIONE);
      await pagina.getByRole("button", { name: "Crea account" }).click();
      await expect(pagina.getByText(/devi accettare i termini/)).toBeVisible();
    },
  },
  {
    nome: "email non valida",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await compilaRegistrazione(pagina, "non-una-email");
      await expect(pagina.locator(".campo-errore")).toContainText("L'indirizzo email non è valido");
    },
  },
  {
    nome: "email già registrata",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await compilaRegistrazione(pagina, AMMINISTRATORE.email);
      await expect(pagina.locator(".campo-errore")).toBeVisible();
    },
  },
  {
    nome: "password troppo corta",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await compilaRegistrazione(pagina, nuovaEmail(), "corta");
      await expect(pagina.locator(".campo-errore")).toContainText("12 caratteri");
    },
  },
  {
    nome: "servizio non disponibile",
    percorso: REGISTRAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await conErrore(pagina, "/account/registrazione");
      await compilaRegistrazione(pagina, nuovaEmail());
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "vuoto",
    percorso: RECUPERO,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(RECUPERO);
      await expect(
        pagina.getByRole("heading", { name: "Recupera la password", level: 1 }),
      ).toBeVisible();
    },
  },
  {
    nome: "link inviato",
    percorso: RECUPERO,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(RECUPERO);
      await pagina.getByLabel("Email").fill(nuovaEmail());
      await pagina.getByRole("button", { name: "Invia il link" }).click();
      await expect(pagina.getByRole("status")).toBeVisible();
    },
  },
  {
    nome: "senza token nel link",
    percorso: REIMPOSTAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(REIMPOSTAZIONE);
      await expect(pagina.getByRole("alert")).toContainText("Il link è incompleto");
    },
  },
  {
    nome: "modulo con token",
    percorso: REIMPOSTAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(`${REIMPOSTAZIONE}${TOKEN}`);
      await expect(pagina.getByLabel("Nuova password")).toBeVisible();
    },
  },
  {
    nome: "link non valido dal server",
    percorso: REIMPOSTAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(`${REIMPOSTAZIONE}${TOKEN}`);
      await pagina.getByLabel("Nuova password").fill(PASSWORD);
      await pagina.getByRole("button", { name: "Salva la password" }).click();
      await expect(pagina.getByRole("link", { name: "Chiedi un nuovo link" })).toBeVisible();
    },
  },
  {
    nome: "password troppo corta",
    percorso: REIMPOSTAZIONE,
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto(`${REIMPOSTAZIONE}${TOKEN}`);
      await pagina.getByLabel("Nuova password").fill("corta");
      await pagina.getByRole("button", { name: "Salva la password" }).click();
      await expect(pagina.locator(".campo-errore")).toContainText("12 caratteri");
    },
  },
  {
    nome: "pronto",
    percorso: ACCOUNT,
    come: "utente",
    apri: async (pagina) => {
      await conUtenteNuovo(pagina);
      await pagina.goto(ACCOUNT);
      await expect(pagina.getByRole("heading", { name: "Il tuo account", level: 1 })).toBeVisible();
    },
  },
  {
    nome: "eliminazione senza password",
    percorso: ACCOUNT,
    come: "utente",
    apri: async (pagina) => {
      await conUtenteNuovo(pagina);
      await pagina.goto(ACCOUNT);
      await pagina.getByRole("button", { name: "Elimina l'account" }).click();
      await expect(pagina.locator(".campo-errore")).toContainText("Inserisci la password");
    },
  },
  {
    nome: "eliminazione con password errata",
    percorso: ACCOUNT,
    come: "utente",
    apri: async (pagina) => {
      await conUtenteNuovo(pagina);
      await pagina.goto(ACCOUNT);
      await pagina.getByLabel("Password").fill("password sbagliata di prova");
      await pagina.getByRole("button", { name: "Elimina l'account" }).click();
      await expect(pagina.locator(".campo-errore")).toContainText("La password non è corretta");
    },
  },
  {
    nome: "uscita non riuscita",
    percorso: ACCOUNT,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, "/account/uscita");
      await pagina.goto(ACCOUNT);
      await pagina.getByRole("button", { name: "Esci" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "testo dei termini",
    percorso: "/termini",
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto("/termini");
      await expect(pagina.getByRole("heading", { name: "Termini d'uso", level: 1 })).toBeVisible();
    },
  },
  {
    nome: "testo dell'informativa",
    percorso: "/informativa",
    come: "visitatore",
    apri: async (pagina) => {
      await pagina.goto("/informativa");
      await expect(
        pagina.getByRole("heading", { name: "Informativa sulla privacy", level: 1 }),
      ).toBeVisible();
    },
  },
];
