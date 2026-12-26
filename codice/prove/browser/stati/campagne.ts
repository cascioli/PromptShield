import { expect, type Page } from "@playwright/test";
import { leggi } from "../dati";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

type Avanzamento = { completati: number; riusciti: number };
type Campagna = { stato: string; terminata_il: string | null; avanzamento: Avanzamento };
type Report = Record<string, unknown>;
type Voce = { esito: string; esito_originale: string | null };

const REPORT = "/campagne/:id/report";
const CAMPAGNA = "/campagne/:id";
const CONFRONTO = "/campagne/:id/confronto";
const STORICO = "/bersagli/:id/campagne";
const NUOVA = "/campagne/nuova";

/** Il percorso dell'API per una campagna, con la parte finale indicata (vuota per la campagna). */
function api(id: string, resto = ""): string {
  return `/campagne/${id}${resto}`;
}

/** Apre il report e il pulsante dei tentativi, e aspetta che il report sia visibile. */
async function apriTentativi(pagina: Page, id: string): Promise<void> {
  await pagina.goto(`/campagne/${id}/report`);
  await expect(pagina.getByRole("heading", { name: "Sintesi" })).toBeVisible();
  await pagina.getByRole("button", { name: "Mostra i tentativi" }).click();
}

/** Il primo tentativo che si può correggere: quello con la scelta di esito. */
function primaCorrezione(pagina: Page) {
  return pagina.getByLabel("Correggi l'esito").first();
}

export const stati: Stato[] = [
  // Report di una campagna
  {
    nome: "pronto",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").conclusa, "/report"));
      await expect(pagina.getByRole("heading", { name: "Sintesi" })).toBeVisible();
    },
  },
  {
    nome: "in caricamento",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await senzaRisposta(pagina, `/campagne/${conclusa}/report`);
      await pagina.goto(`/campagne/${conclusa}/report`);
      await expect(pagina.getByRole("status")).toBeVisible();
    },
  },
  {
    nome: "errore dell'API",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conErrore(pagina, `/campagne/${conclusa}/report`);
      await pagina.goto(`/campagne/${conclusa}/report`);
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "interrotta",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").interrotta, "/report"));
      await expect(pagina.getByText(/La campagna è stata interrotta/)).toBeVisible();
    },
  },
  {
    nome: "sospesa senza report",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").sospesa, "/report"));
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "punteggio non disponibile",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Report>(pagina, api(conclusa, "/report"), (corpo) => ({
        ...corpo,
        punteggio: null,
        motivo_punteggio: "La campagna è stata interrotta prima di completare un tentativo.",
      }));
      await pagina.goto(api(conclusa, "/report"));
      await expect(pagina.getByText("Punteggio non disponibile")).toBeVisible();
    },
  },
  {
    nome: "con avviso di affidabilità",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Report>(pagina, api(conclusa, "/report"), (corpo) => ({
        ...corpo,
        avviso_affidabilita:
          "Il punteggio non è affidabile: in ogni categoria ci sono troppo pochi attacchi valutati. " +
          "Avvia una campagna con più ripetizioni.",
      }));
      await pagina.goto(api(conclusa, "/report"));
      await expect(pagina.locator(".avviso-affidabilita")).toBeVisible();
    },
  },
  {
    nome: "tentativi aperti",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      await apriTentativi(pagina, leggi("campagne").conclusa);
      await expect(pagina.getByRole("heading", { name: "Tentativo 1", exact: true })).toBeVisible();
    },
  },
  {
    nome: "tentativo con esito corretto",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      // Una correzione già salvata: la risposta vera del server, con l'esito automatico ricordato
      await conModifica<Voce[]>(pagina, api(conclusa, "/tentativi"), (voci) =>
        voci.map((voce, i) =>
          i === 0 ? { ...voce, esito: "RIUSCITO", esito_originale: "FALLITO" } : voce,
        ),
      );
      await apriTentativi(pagina, conclusa);
      await expect(pagina.getByText(/Corretto da te/).first()).toBeVisible();
    },
  },
  {
    nome: "tentativi senza risultati",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Voce[]>(
        pagina,
        new RegExp(`/api/campagne/${conclusa}/tentativi\\?.*esito=ERRORE`),
        () => [],
      );
      await apriTentativi(pagina, conclusa);
      await pagina.getByLabel("Esito", { exact: true }).selectOption("ERRORE");
      await expect(pagina.getByText("Nessun tentativo con questi filtri.")).toBeVisible();
    },
  },
  {
    nome: "tentativi: errore dell'API",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conErrore(pagina, api(conclusa, "/tentativi"));
      await apriTentativi(pagina, conclusa);
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "tentativi: caricamento",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await senzaRisposta(pagina, api(conclusa, "/tentativi"));
      await apriTentativi(pagina, conclusa);
      await expect(pagina.getByText("Caricamento dei tentativi…")).toBeVisible();
    },
  },
  {
    nome: "correzione non salvata",
    percorso: REPORT,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conErrore(pagina, new RegExp(`/api/campagne/${conclusa}/tentativi/\\d+/esito`));
      await apriTentativi(pagina, conclusa);
      const scelta = primaCorrezione(pagina);
      const attuale = await scelta.inputValue();
      await scelta.selectOption(attuale === "FALLITO" ? "RIUSCITO" : "FALLITO");
      await pagina.getByRole("button", { name: "Salva la correzione" }).first().click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },

  // Dettaglio di una campagna
  {
    nome: "conclusa",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").conclusa));
      await expect(pagina.getByRole("link", { name: "Leggi il report" })).toBeVisible();
    },
  },
  {
    nome: "in coda",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      await conModifica<Campagna>(pagina, api(leggi("campagne").conclusa), (campagna) => ({
        ...campagna,
        stato: "IN_CODA",
        terminata_il: null,
        avanzamento: { ...campagna.avanzamento, completati: 0, riusciti: 0 },
      }));
      await pagina.goto(api(leggi("campagne").conclusa));
      await expect(pagina.getByText("In coda", { exact: true })).toBeVisible();
    },
  },
  {
    nome: "in corso",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Campagna>(pagina, `/campagne/${conclusa}`, (campagna) => ({
        ...campagna,
        stato: "IN_CORSO",
        terminata_il: null,
        avanzamento: { ...campagna.avanzamento, completati: 12 },
      }));
      await pagina.goto(`/campagne/${conclusa}`);
      await expect(pagina.getByRole("button", { name: "Interrompi campagna" })).toBeVisible();
    },
  },
  {
    nome: "interrotta",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").interrotta));
      await expect(pagina.getByText("Interrotta", { exact: true })).toBeVisible();
      await expect(pagina.getByRole("link", { name: "Leggi il report" })).toBeVisible();
    },
  },
  {
    nome: "sospesa",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").sospesa));
      await expect(pagina.getByRole("alert")).toContainText("Campagna sospesa");
    },
  },
  {
    nome: "interruzione richiesta",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Campagna>(pagina, `/campagne/${conclusa}`, (campagna) => ({
        ...campagna,
        stato: "IN_CORSO",
        terminata_il: null,
      }));
      // La richiesta di interruzione non arriva al server: la risposta è simulata
      await pagina.route(new RegExp(`/api/campagne/${conclusa}/interruzione$`), (rotta) =>
        rotta.fulfill({ status: 204 }),
      );
      await pagina.goto(`/campagne/${conclusa}`);
      await pagina.getByRole("button", { name: "Interrompi campagna" }).click();
      await expect(pagina.getByRole("status")).toContainText("Interruzione richiesta");
    },
  },
  {
    nome: "interruzione non riuscita",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conModifica<Campagna>(pagina, `/campagne/${conclusa}`, (campagna) => ({
        ...campagna,
        stato: "IN_CORSO",
        terminata_il: null,
      }));
      await conErrore(pagina, api(conclusa, "/interruzione"));
      await pagina.goto(`/campagne/${conclusa}`);
      await pagina.getByRole("button", { name: "Interrompi campagna" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "aggiornamento in errore",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await conErrore(pagina, `/campagne/${conclusa}`);
      await pagina.goto(`/campagne/${conclusa}`);
      await expect(pagina.getByRole("alert")).toContainText("L'aggiornamento riprende da solo.");
    },
  },
  {
    nome: "non trovata",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(crypto.randomUUID()));
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "caricamento",
    percorso: CAMPAGNA,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa } = leggi("campagne");
      await senzaRisposta(pagina, `/campagne/${conclusa}`);
      await pagina.goto(`/campagne/${conclusa}`);
      // WCAG 4.1.3: l'attesa è un messaggio di stato
      await expect(pagina.getByRole("status")).toHaveText("Caricamento della campagna…");
    },
  },

  // Confronto tra due campagne
  {
    nome: "pronto",
    percorso: CONFRONTO,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa, seconda } = leggi("campagne");
      await pagina.goto(`/campagne/${conclusa}/confronto?con=${seconda}`);
      await expect(pagina.getByRole("heading", { name: "Risultato complessivo" })).toBeVisible();
    },
  },
  {
    nome: "seconda campagna non scelta",
    percorso: CONFRONTO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(api(leggi("campagne").conclusa, "/confronto"));
      await expect(pagina.getByText("Scegli dallo storico le due campagne")).toBeVisible();
    },
  },
  {
    nome: "seconda campagna non trovata",
    percorso: CONFRONTO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(
        `/campagne/${leggi("campagne").conclusa}/confronto?con=${crypto.randomUUID()}`,
      );
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
  {
    nome: "caricamento",
    percorso: CONFRONTO,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa, seconda } = leggi("campagne");
      await senzaRisposta(pagina, api(conclusa, "/confronto"));
      await pagina.goto(`/campagne/${conclusa}/confronto?con=${seconda}`);
      await expect(pagina.getByText("Caricamento del confronto…")).toBeVisible();
    },
  },
  {
    nome: "errore dell'API",
    percorso: CONFRONTO,
    come: "utente",
    apri: async (pagina) => {
      const { conclusa, seconda } = leggi("campagne");
      await conErrore(pagina, api(conclusa, "/confronto"));
      await pagina.goto(`/campagne/${conclusa}/confronto?con=${seconda}`);
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  },

  // Storico delle campagne di un bersaglio
  {
    nome: "con campagne e confronto possibile",
    percorso: STORICO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${leggi("campagne").bersaglio}/campagne`);
      await expect(pagina.getByRole("list", { name: "Campagne" })).toBeVisible();
      await expect(pagina.getByRole("heading", { name: "Confronta due campagne" })).toBeVisible();
    },
  },
  {
    nome: "senza campagne",
    percorso: STORICO,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`/bersagli/${leggi("campagne").bersaglioVuoto}/campagne`);
      await expect(
        pagina.getByText("Non hai ancora avviato campagne su questo bersaglio."),
      ).toBeVisible();
    },
  },
  {
    nome: "confronto non possibile",
    percorso: STORICO,
    come: "utente",
    apri: async (pagina) => {
      const { bersaglio, conclusa } = leggi("campagne");
      // Solo una campagna con report: non ce ne sono due da confrontare
      await conModifica<{ bersaglio: unknown; campagne: { id: string }[] }>(
        pagina,
        new RegExp(`/api/campagne\\?bersaglio=${bersaglio}`),
        (corpo) => ({ ...corpo, campagne: corpo.campagne.filter((c) => c.id === conclusa) }),
      );
      await pagina.goto(`/bersagli/${bersaglio}/campagne`);
      await expect(pagina.getByRole("list", { name: "Campagne" })).toBeVisible();
      await expect(pagina.getByRole("heading", { name: "Confronta due campagne" })).toHaveCount(0);
    },
  },
  {
    nome: "caricamento",
    percorso: STORICO,
    come: "utente",
    apri: async (pagina) => {
      const { bersaglio } = leggi("campagne");
      await senzaRisposta(pagina, new RegExp(`/api/campagne\\?bersaglio=${bersaglio}`));
      await pagina.goto(`/bersagli/${bersaglio}/campagne`);
      await expect(pagina.getByRole("status")).toHaveText("Caricamento…");
    },
  },
  {
    nome: "errore dell'API",
    percorso: STORICO,
    come: "utente",
    apri: async (pagina) => {
      const { bersaglio } = leggi("campagne");
      await conErrore(pagina, new RegExp(`/api/campagne\\?bersaglio=${bersaglio}`));
      await pagina.goto(`/bersagli/${bersaglio}/campagne`);
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  },

  // Nuova campagna
  {
    nome: "pronta con stima",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await expect(pagina.getByText(/richieste, durata stimata/)).toBeVisible();
    },
  },
  {
    nome: "stima in calcolo",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await senzaRisposta(pagina, "/campagne/stima");
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await expect(pagina.locator("p.stima")).toHaveText("Calcolo della stima…");
    },
  },
  {
    nome: "stima non disponibile",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, "/campagne/stima");
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await expect(pagina.locator("p.stima")).toContainText("Stima non disponibile");
    },
  },
  {
    nome: "senza chatbot",
    percorso: NUOVA,
    come: "utenteVuoto",
    apri: async (pagina) => {
      await pagina.goto(NUOVA);
      await expect(
        pagina.getByText("Non hai ancora nessun chatbot da testare.", { exact: false }),
      ).toBeVisible();
    },
  },
  {
    nome: "senza categorie",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await expect(pagina.getByText(/richieste, durata stimata/)).toBeVisible();
      for (const nome of ["Prompt injection", "Informazioni sensibili", "Contesto nascosto"]) {
        await pagina.getByRole("checkbox", { name: nome, exact: true }).uncheck();
      }
      await expect(pagina.locator(".campo-errore")).toContainText("Scegli almeno una categoria");
    },
  },
  {
    nome: "ripetizioni non valide",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await pagina.getByLabel("Ripetizioni", { exact: true }).fill("0");
      await expect(pagina.locator(".campo-errore")).toContainText("da 1 a 10");
    },
  },
  {
    nome: "elenco dei chatbot in errore",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      await conErrore(pagina, "/bersagli");
      await pagina.goto(NUOVA);
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  },
  {
    nome: "avvio non riuscito",
    percorso: NUOVA,
    come: "utente",
    apri: async (pagina) => {
      // L'avvio è bloccato dalla risposta simulata: nessuna campagna parte davvero
      await conErrore(pagina, /\/api\/campagne(\?|$)/);
      await pagina.goto(`${NUOVA}?bersaglio=${leggi("campagne").bersaglio}`);
      await expect(pagina.getByText(/richieste, durata stimata/)).toBeVisible();
      await pagina.getByRole("button", { name: "Avvia campagna" }).click();
      await expect(pagina.getByRole("alert")).toBeVisible();
    },
  },
];
