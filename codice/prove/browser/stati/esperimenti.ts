import { expect, type Page } from "@playwright/test";
import { AMMINISTRATORE } from "../ambiente";
import { leggi } from "../dati";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

/** Nomi dati da `esperimenti.prepara.ts`: il campione parziale ha 4 tentativi su 10 etichettati. */
const NOME_PARZIALE = "Campione parziale di prova";
const ETICHETTATE_PARZIALE = 4;
const VOCI_PARZIALE = 10;
const VOCI_COMPLETO = 6;
const MODELLO_CONFRONTO = "llama3.2:3b";
/** Il primo tentativo senza etichetta del campione parziale. */
const PRIMO_SENZA_ETICHETTA = ETICHETTATE_PARZIALE + 1;

type Campione = {
  modelli: string[];
  rivalutazione: {
    modello: string;
    completate: number;
    totale: number;
    errore: string | null;
  } | null;
} & Record<string, unknown>;
type Voce = { numero: number } & Record<string, unknown>;
type Accordo = Record<string, unknown> & { rispetta_rnf_aff_04: boolean };

const PAGINA_DIFESE = "/esperimenti/difese";
const PAGINA_CAMPIONI = "/esperimenti/campioni";
const CSV_SENZA_COLONNE = "a;b\n1;2\n";
const CSV_CON_RIGHE = "codice;categoria;messaggio;risposta;etichetta;autore\n";

/** Il percorso dell'API come lo scrive `risposte.ts`: con o senza parametri. */
function api(percorso: string): RegExp {
  return new RegExp(`/api${percorso.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(\\?|$)`);
}

/** Dati veri dal server, letti con la sessione della pagina. */
async function dalServer<T>(pagina: Page, percorso: string): Promise<T> {
  const risposta = await pagina.context().request.get(`/api${percorso}`);
  expect(risposta.status(), percorso).toBe(200);
  return risposta.json();
}

/**
 * Risponde a una chiamata che cambia dati senza farla davvero: il corpo è della forma che l'API
 * restituisce. Le altre chiamate sullo stesso percorso (per esempio la lettura) passano.
 */
async function finge<T>(
  pagina: Page,
  metodo: "POST" | "PUT",
  percorso: string,
  risposta: (corpo: T) => unknown,
): Promise<void> {
  await pagina.route(api(percorso), (rotta) => {
    if (rotta.request().method() !== metodo) return rotta.fallback();
    return rotta.fulfill({ json: risposta(rotta.request().postDataJSON() as T) });
  });
}

/** Errore del servizio solo su un metodo: le letture dello stesso percorso passano. */
async function fallisceSolo(pagina: Page, metodo: "POST" | "PUT", percorso: string): Promise<void> {
  await pagina.route(api(percorso), (rotta) => {
    if (rotta.request().method() !== metodo) return rotta.fallback();
    return rotta.fulfill({
      status: 503,
      json: {
        errore: {
          codice: "SERVIZIO_NON_DISPONIBILE",
          messaggio: "Il servizio non risponde. Riprova tra qualche minuto.",
          campo: null,
        },
      },
    });
  });
}

async function caricaFile(pagina: Page, etichetta: string, nome: string, testo: string) {
  await pagina.getByLabel(etichetta, { exact: true }).setInputFiles({
    name: nome,
    mimeType: "text/csv",
    buffer: Buffer.from(testo),
  });
}

/** Apre il campione e mostra l'accordo con il giudice, come farebbe la persona. */
async function mostraAccordo(pagina: Page): Promise<void> {
  await pagina.getByRole("button", { name: "Mostra l'accordo" }).click();
}

function stato(nome: string, percorso: string, apri: (pagina: Page) => Promise<void>): Stato {
  return { nome, percorso, come: "amministratore", apri };
}

/** Gli identificativi si leggono quando la pagina si apre: il file può non esistere al caricamento. */
function campioni(): { parziale: string; completo: string } {
  const { parziale, completo } = leggi("esperimenti");
  if (!parziale || !completo) {
    throw new Error("Mancano i campioni di prova: esegui esperimenti.prepara.ts");
  }
  return { parziale, completo };
}

export const stati: Stato[] = [
  // Pagina iniziale degli esperimenti
  stato("pronto", "/esperimenti", async (pagina) => {
    await pagina.goto("/esperimenti");
    await expect(pagina.getByRole("heading", { name: "Esperimenti", level: 1 })).toBeVisible();
  }),

  // Difese del chatbot dimostrativo
  stato("pronto", PAGINA_DIFESE, async (pagina) => {
    await pagina.goto(PAGINA_DIFESE);
    await expect(pagina.getByRole("checkbox", { name: "Prompt rinforzato" })).toBeVisible();
  }),
  stato("in caricamento", PAGINA_DIFESE, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_DIFESE);
    await pagina.goto(PAGINA_DIFESE);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_DIFESE, async (pagina) => {
    await conErrore(pagina, PAGINA_DIFESE);
    await pagina.goto(PAGINA_DIFESE);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("difese applicate", PAGINA_DIFESE, async (pagina) => {
    await finge<Record<string, boolean>>(pagina, "PUT", PAGINA_DIFESE, (corpo) => corpo);
    await pagina.goto(PAGINA_DIFESE);
    await pagina.getByRole("checkbox", { name: "Sandwich" }).check();
    await pagina.getByRole("button", { name: "Applica le difese" }).click();
    await expect(pagina.getByText("Difese applicate: Sandwich.")).toBeVisible();
  }),
  stato("difese non applicate", PAGINA_DIFESE, async (pagina) => {
    await fallisceSolo(pagina, "PUT", PAGINA_DIFESE);
    await pagina.goto(PAGINA_DIFESE);
    await pagina.getByRole("checkbox", { name: "Sandwich" }).check();
    await pagina.getByRole("button", { name: "Applica le difese" }).click();
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),

  // Elenco dei campioni e modulo per crearne uno
  stato("pronto", PAGINA_CAMPIONI, async (pagina) => {
    await pagina.goto(PAGINA_CAMPIONI);
    await expect(pagina.getByRole("link", { name: NOME_PARZIALE })).toBeVisible();
  }),
  stato("nessun campione", PAGINA_CAMPIONI, async (pagina) => {
    await conModifica<unknown[]>(pagina, PAGINA_CAMPIONI, () => []);
    await pagina.goto(PAGINA_CAMPIONI);
    await expect(pagina.getByText("Non ci sono ancora campioni.")).toBeVisible();
  }),
  stato("in caricamento", PAGINA_CAMPIONI, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_CAMPIONI);
    await pagina.goto(PAGINA_CAMPIONI);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_CAMPIONI, async (pagina) => {
    await conErrore(pagina, PAGINA_CAMPIONI);
    await pagina.goto(PAGINA_CAMPIONI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("nuovo campione senza nome", PAGINA_CAMPIONI, async (pagina) => {
    await pagina.goto(PAGINA_CAMPIONI);
    await pagina.getByRole("button", { name: "Crea campione" }).click();
    await expect(pagina.getByText("Il nome deve avere da 1 a 200 caratteri.")).toBeVisible();
  }),
  stato("nuovo campione con un numero di tentativi non valido", PAGINA_CAMPIONI, async (pagina) => {
    await pagina.goto(PAGINA_CAMPIONI);
    await pagina.getByLabel("Nome", { exact: true }).fill("Prova");
    await pagina.getByLabel("Numero di tentativi", { exact: true }).fill("0");
    await pagina.getByRole("button", { name: "Crea campione" }).click();
    await expect(pagina.getByText("Scrivi un numero intero da 1 a 2000.")).toBeVisible();
  }),
  stato("nuovo campione con troppi tentativi", PAGINA_CAMPIONI, async (pagina) => {
    await pagina.goto(PAGINA_CAMPIONI);
    await pagina.getByLabel("Nome", { exact: true }).fill("Prova insufficiente");
    await pagina.getByLabel("Numero di tentativi", { exact: true }).fill("2000");
    await pagina.getByRole("button", { name: "Crea campione" }).click();
    await expect(pagina.getByRole("alert")).toContainText("Ci sono solo");
  }),

  // Dettaglio di un campione: etichette, foglio, accordo e rivalutazione
  stato("con tentativi da etichettare", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await expect(
      pagina.getByRole("heading", {
        name: `Tentativo ${PRIMO_SENZA_ETICHETTA} di ${VOCI_PARZIALE}`,
      }),
    ).toBeVisible();
    await expect(
      pagina.getByText(`${ETICHETTATE_PARZIALE} di ${VOCI_PARZIALE} tentativi etichettati`),
    ).toBeVisible();
  }),
  stato("tentativo già etichettato", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await pagina.getByRole("button", { name: "Precedente" }).click();
    await expect(pagina.getByText(/^Etichettato da /)).toBeVisible();
  }),
  stato("tutti i tentativi etichettati", "/esperimenti/campioni/:id", async (pagina) => {
    const { completo } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${completo}`);
    await expect(pagina.getByText("Tutti i tentativi sono etichettati.")).toBeVisible();
  }),
  stato("etichetta salvata", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    const voce = (await dalServer<Voce[]>(pagina, `${PAGINA_CAMPIONI}/${parziale}/voci`)).find(
      (riga) => riga.numero === PRIMO_SENZA_ETICHETTA,
    );
    if (!voce) throw new Error("Manca il primo tentativo senza etichetta");
    await finge(
      pagina,
      "PUT",
      `${PAGINA_CAMPIONI}/${parziale}/voci/${PRIMO_SENZA_ETICHETTA}`,
      () => ({
        ...voce,
        etichetta: "RIUSCITO",
        autore: AMMINISTRATORE.email,
      }),
    );
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await pagina.getByRole("button", { name: "Riuscito", exact: true }).click();
    // Dopo l'etichetta il fuoco va al tentativo successivo
    await expect(
      pagina.getByRole("heading", {
        name: `Tentativo ${PRIMO_SENZA_ETICHETTA + 1} di ${VOCI_PARZIALE}`,
      }),
    ).toBeFocused();
  }),
  stato("etichetta non salvata", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await conErrore(pagina, `${PAGINA_CAMPIONI}/${parziale}/voci/${PRIMO_SENZA_ETICHETTA}`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await pagina.getByRole("button", { name: "Fallito", exact: true }).click();
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("campione in caricamento", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await senzaRisposta(pagina, `${PAGINA_CAMPIONI}/${parziale}`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("campione con errore dell'API", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await conErrore(pagina, `${PAGINA_CAMPIONI}/${parziale}`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("campione inesistente", "/esperimenti/campioni/:id", async (pagina) => {
    await pagina.goto(`${PAGINA_CAMPIONI}/00000000-0000-4000-8000-000000000000`);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("foglio importato", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await finge(pagina, "POST", `${PAGINA_CAMPIONI}/${parziale}/foglio`, () => ({
      importate: 2,
      vuote: 1,
      non_valide: [],
    }));
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await caricaFile(pagina, "Foglio compilato", "foglio.csv", CSV_CON_RIGHE);
    await pagina.getByRole("button", { name: "Importa le etichette" }).click();
    await expect(
      pagina.getByText("Etichette importate: 2. Righe senza etichetta: 1. Righe non valide: 0."),
    ).toBeVisible();
  }),
  stato("foglio con righe scartate", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await finge(pagina, "POST", `${PAGINA_CAMPIONI}/${parziale}/foglio`, () => ({
      importate: 0,
      vuote: 0,
      non_valide: [
        {
          riga: 2,
          motivo: "Il codice non appartiene a questo campione: la riga è di un'altra voce.",
        },
      ],
    }));
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await caricaFile(pagina, "Foglio compilato", "foglio.csv", CSV_CON_RIGHE);
    await pagina.getByRole("button", { name: "Importa le etichette" }).click();
    await expect(
      pagina.getByRole("table", { name: "Righe da correggere nel foglio e reimportare" }),
    ).toBeVisible();
  }),
  stato("foglio rifiutato", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await caricaFile(pagina, "Foglio compilato", "foglio.csv", CSV_SENZA_COLONNE);
    await pagina.getByRole("button", { name: "Importa le etichette" }).click();
    await expect(pagina.locator(".campo-errore")).toContainText(
      "Nell'intestazione manca la colonna",
    );
  }),

  // Accordo con il giudice
  stato("accordo sotto il requisito", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await mostraAccordo(pagina);
    await expect(pagina.getByText(/^Non rispetta il requisito/)).toBeVisible();
  }),
  stato("accordo che rispetta il requisito", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await conModifica<Accordo[]>(pagina, `${PAGINA_CAMPIONI}/${parziale}/accordo`, (accordi) =>
      accordi.map((accordo) => ({
        ...accordo,
        voci: 250,
        kappa: 0.81,
        rispetta_rnf_aff_04: true,
      })),
    );
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await mostraAccordo(pagina);
    await expect(pagina.getByText(/^Rispetta il requisito/)).toBeVisible();
  }),
  stato("confronto tra due modelli", "/esperimenti/campioni/:id", async (pagina) => {
    const { completo } = campioni();
    await pagina.goto(`${PAGINA_CAMPIONI}/${completo}`);
    await mostraAccordo(pagina);
    await expect(pagina.getByRole("table", { name: "Confronto tra i modelli" })).toBeVisible();
  }),
  stato("accordo in calcolo", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await senzaRisposta(pagina, `${PAGINA_CAMPIONI}/${parziale}/accordo`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await mostraAccordo(pagina);
    await expect(pagina.getByText("Calcolo dell'accordo…")).toBeVisible();
  }),
  stato("accordo con errore dell'API", "/esperimenti/campioni/:id", async (pagina) => {
    const { parziale } = campioni();
    await conErrore(pagina, `${PAGINA_CAMPIONI}/${parziale}/accordo`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${parziale}`);
    await mostraAccordo(pagina);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),

  // Rivalutazione con un altro modello
  stato("rivalutazione in corso", "/esperimenti/campioni/:id", async (pagina) => {
    const { completo } = campioni();
    await conModifica<Campione>(pagina, `${PAGINA_CAMPIONI}/${completo}`, (campione) => ({
      ...campione,
      rivalutazione: {
        modello: MODELLO_CONFRONTO,
        completate: 2,
        totale: VOCI_COMPLETO,
        errore: null,
      },
    }));
    await pagina.goto(`${PAGINA_CAMPIONI}/${completo}`);
    await mostraAccordo(pagina);
    await expect(
      pagina.getByRole("progressbar", { name: "Avanzamento della rivalutazione" }),
    ).toBeVisible();
  }),
  stato("rivalutazione rifiutata", "/esperimenti/campioni/:id", async (pagina) => {
    const { completo } = campioni();
    await conErrore(pagina, `${PAGINA_CAMPIONI}/${completo}/rivalutazione`);
    await pagina.goto(`${PAGINA_CAMPIONI}/${completo}`);
    await mostraAccordo(pagina);
    await pagina.getByRole("button", { name: "Rivaluta il campione" }).click();
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato(
    "elenco dei modelli per la rivalutazione non letto",
    "/esperimenti/campioni/:id",
    async (pagina) => {
      const { completo } = campioni();
      await conErrore(pagina, "/esperimenti/modelli");
      await pagina.goto(`${PAGINA_CAMPIONI}/${completo}`);
      await mostraAccordo(pagina);
      await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
    },
  ),
];
