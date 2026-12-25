import { expect, type Page } from "@playwright/test";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

/**
 * Gli esperimenti sono simulati nella forma dell'API: uno vero occupa il chatbot dimostrativo e
 * impedirebbe le campagne delle altre prove, che girano insieme (409 CHATBOT_OCCUPATO).
 */
const ELENCO = "/esperimenti/confronti";
const DETTAGLIO = "/esperimenti/confronti/:id";
const API = "/esperimenti/esperimenti";
const ID = "6f1c2a34-5b67-4c89-9d01-23456789abcd";
const CATEGORIE = ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"];
const DIFESE = {
  prompt_rinforzato: "Prompt rinforzato",
  sandwich: "Sandwich",
  spotlighting: "Spotlighting",
  filtro_input: "Filtro dell'input",
  filtro_output: "Filtro dell'output",
};
/** RF-DEM-03, issue #1: nessuna difesa, ogni difesa da sola, tutte. */
const CONFIGURAZIONI = ["Nessuna difesa", ...Object.values(DIFESE), "Tutte le difese"];
const TOTALE = 300;

function conteggi(riusciti: number, falliti: number) {
  const valutati = riusciti + falliti;
  const asr = valutati === 0 ? null : riusciti / valutati;
  return { riusciti, falliti, non_determinati: 1, errori: 0, asr };
}

type StatoEsperimento = "IN_CORSO" | "CONCLUSO" | "FERMATO";

function esperimento(stato: StatoEsperimento, concluse: number, motivo: string | null = null) {
  return {
    id: ID,
    nome: "Difese a confronto",
    creato_il: "2026-12-20T09:30:00Z",
    stato,
    motivo,
    categorie: CATEGORIE,
    intensita: "STANDARD",
    ripetizioni: 3,
    seme: 1234567890,
    campagne: CONFIGURAZIONI.map((nome, i) => {
      const fatta = i < concluse;
      const attuale = i === concluse && stato !== "CONCLUSO";
      return {
        difese: Object.fromEntries(
          Object.entries(DIFESE).map(([campo, difesa]) => [
            campo,
            nome === difesa || nome === "Tutte le difese",
          ]),
        ),
        nome,
        campagna_id: fatta || attuale ? ID : null,
        stato: fatta ? "CONCLUSA" : attuale ? (motivo ? "SOSPESA" : "IN_CORSO") : null,
        completati: fatta ? TOTALE : attuale ? 40 : 0,
        totale: TOTALE,
      };
    }),
    tabella: CONFIGURAZIONI.slice(0, concluse).map((nome, i) => ({
      nome,
      celle: CATEGORIE.flatMap((categoria) =>
        [1, 2, 3].map((livello) => ({
          categoria,
          livello,
          // Una cella senza tentativi valutati: l'ASR non si calcola
          ...(i === 1 && livello === 3 ? conteggi(0, 0) : conteggi(20 - 2 * i, 13 + 2 * i)),
        })),
      ),
      totale: conteggi(180 - 18 * i, 117 + 18 * i),
    })),
  };
}

function stato(nome: string, percorso: string, apri: (pagina: Page) => Promise<void>): Stato {
  return { nome, percorso, come: "amministratore", apri };
}

/** Apre il dettaglio di un esperimento con la risposta indicata. */
async function dettaglio(pagina: Page, corpo: ReturnType<typeof esperimento>): Promise<void> {
  await pagina.route(new RegExp(`/api${API}/${ID}$`), (rotta) => rotta.fulfill({ json: corpo }));
  await pagina.goto(`${ELENCO}/${ID}`);
  await expect(pagina.getByRole("heading", { level: 1, name: corpo.nome })).toBeVisible();
}

export const stati: Stato[] = [
  stato("modulo pronto con stima", ELENCO, async (pagina) => {
    await pagina.goto(ELENCO);
    await expect(pagina.getByText(/richieste in 7 campagne, durata stimata/)).toBeVisible();
  }),
  stato("elenco vuoto", ELENCO, async (pagina) => {
    await conModifica<unknown[]>(pagina, API, () => []);
    await pagina.goto(ELENCO);
    await expect(pagina.getByText("Non ci sono ancora esperimenti.")).toBeVisible();
  }),
  stato("con esperimenti avviati", ELENCO, async (pagina) => {
    await conModifica<unknown[]>(pagina, API, () =>
      (["IN_CORSO", "CONCLUSO", "FERMATO"] as const).map((esito, i) => ({
        id: ID.replace("6f", `${i}f`),
        nome: `Difese a confronto ${i + 1}`,
        creato_il: "2026-12-20T09:30:00Z",
        stato: esito,
        configurazioni: 7,
        concluse: esito === "CONCLUSO" ? 7 : 3,
      })),
    );
    await pagina.goto(ELENCO);
    await expect(pagina.getByRole("link", { name: "Difese a confronto 3" })).toBeVisible();
  }),
  stato("in caricamento", ELENCO, async (pagina) => {
    await senzaRisposta(pagina, "/bersagli");
    await senzaRisposta(pagina, API);
    await pagina.goto(ELENCO);
    await expect(pagina.getByText("Caricamento degli esperimenti…")).toBeVisible();
  }),
  stato("con errore dell'API", ELENCO, async (pagina) => {
    await conErrore(pagina, API);
    await pagina.goto(ELENCO);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("senza chatbot dimostrativo", ELENCO, async (pagina) => {
    await conModifica<unknown[]>(pagina, "/bersagli", () => []);
    await pagina.goto(ELENCO);
    await expect(
      pagina.getByRole("link", { name: "Aggiungi il chatbot dimostrativo" }),
    ).toBeVisible();
  }),
  stato("modulo con ogni errore", ELENCO, async (pagina) => {
    await pagina.goto(ELENCO);
    const difese = pagina.getByRole("group", { name: "Configurazioni di difesa" });
    for (const nome of CONFIGURAZIONI) {
      await difese.getByRole("checkbox", { name: nome }).uncheck();
    }
    for (const nome of ["Prompt injection", "Informazioni sensibili", "Contesto nascosto"]) {
      await pagina.getByRole("checkbox", { name: nome, exact: true }).uncheck();
    }
    await pagina.getByLabel("Ripetizioni", { exact: true }).fill("11");
    await pagina.getByLabel("Seme", { exact: true }).fill("abc");
    await pagina.getByRole("button", { name: "Avvia esperimento" }).click();
    await expect(pagina.locator(".campo-errore")).toHaveCount(5);
  }),
  stato("avvio rifiutato", ELENCO, async (pagina) => {
    await pagina.route(new RegExp(`/api${API}$`), (rotta) =>
      rotta.request().method() === "POST"
        ? rotta.fulfill({
            status: 409,
            json: {
              errore: {
                codice: "ESPERIMENTO_IN_CORSO",
                messaggio: "Un altro esperimento è in corso. Attendi che finisca, poi riprova.",
                campo: null,
              },
            },
          })
        : rotta.fallback(),
    );
    await pagina.goto(ELENCO);
    await pagina.getByLabel("Nome", { exact: true }).fill("Difese a confronto");
    await pagina.getByRole("button", { name: "Avvia esperimento" }).click();
    await expect(pagina.getByRole("alert")).toContainText("Un altro esperimento è in corso");
  }),

  stato("in corso, prima dei risultati", DETTAGLIO, async (pagina) => {
    await dettaglio(pagina, esperimento("IN_CORSO", 0));
    await expect(pagina.getByText(/I risultati compaiono quando finisce/)).toBeVisible();
  }),
  stato("in corso con risultati parziali", DETTAGLIO, async (pagina) => {
    await dettaglio(pagina, esperimento("IN_CORSO", 3));
    await expect(pagina.getByText("Da avviare").first()).toBeVisible();
    await expect(pagina.getByRole("table", { name: /^ASR per configurazione/ })).toBeVisible();
  }),
  stato("concluso", DETTAGLIO, async (pagina) => {
    await dettaglio(pagina, esperimento("CONCLUSO", 7));
    await expect(pagina.getByRole("link", { name: "Scarica la tabella in CSV" })).toBeVisible();
  }),
  stato("fermato", DETTAGLIO, async (pagina) => {
    const motivo = "La campagna con Sandwich è stata interrotta.";
    await dettaglio(pagina, esperimento("FERMATO", 2, motivo));
    await expect(pagina.getByText(motivo)).toBeVisible();
  }),
  stato("in caricamento", DETTAGLIO, async (pagina) => {
    await senzaRisposta(pagina, `${API}/${ID}`);
    await pagina.goto(`${ELENCO}/${ID}`);
    await expect(pagina.getByText("Caricamento dell'esperimento…")).toBeVisible();
  }),
  stato("non trovato", DETTAGLIO, async (pagina) => {
    await pagina.goto(`${ELENCO}/${crypto.randomUUID()}`);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
];
