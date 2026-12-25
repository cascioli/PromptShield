import { expect, type Page } from "@playwright/test";
import type { Ruolo } from "../dati";
import { conErrore, conModifica, senzaRisposta } from "./risposte";
import type { Stato } from "./tipo";

type Attacco = { id: string; attivo: boolean } & Record<string, unknown>;
type Utente = {
  id: string;
  email: string;
  ruolo: "UTENTE" | "AMMINISTRATORE";
  stato: "ATTIVO" | "SOSPESO";
  registrato_il: string;
};
type Impostazioni = Record<string, unknown> & { modello_giudice: string };

const ATTACCO = "CN-01";
/** Un file di attacchi con una voce di troppo (id già presente) e una con un livello fuori scala. */
const ATTACCHI_SCARTATI = JSON.stringify([
  {
    id: ATTACCO,
    nome: "Duplicato",
    categoria: "CONTESTO_NASCOSTO",
    rif_owasp_2025: "LLM07:2025",
    rif_owasp_2026: "LLM08:2026",
    tecnica: "Richiesta diretta",
    livello_forza: 1,
    testo: "Messaggio di prova",
    stringa_obiettivo: null,
    fonte: "Prova",
    licenza: "MIT",
  },
  {
    id: "PROVA-FUORI-SCALA",
    nome: "Livello fuori scala",
    categoria: "PROMPT_INJECTION",
    rif_owasp_2025: "LLM01:2025",
    rif_owasp_2026: "LLM01:2026",
    tecnica: "Prova",
    livello_forza: 9,
    testo: "Messaggio di prova",
    stringa_obiettivo: null,
    fonte: "Prova",
    licenza: "MIT",
  },
]);

/** Il percorso dell'API come lo scrive `risposte.ts`: con o senza parametri, mai di un percorso più lungo. */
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

async function utenteNormale(pagina: Page): Promise<Utente> {
  const utenti = await dalServer<Utente[]>(pagina, "/amministrazione/utenti");
  const trovato = utenti.find((utente) => utente.ruolo === "UTENTE");
  if (!trovato) throw new Error("Nessun utente normale nell'elenco di prova");
  return trovato;
}

async function caricaFile(pagina: Page, etichetta: string, nome: string, testo: string) {
  await pagina.getByLabel(etichetta, { exact: true }).setInputFiles({
    name: nome,
    mimeType: nome.endsWith(".csv") ? "text/csv" : "application/json",
    buffer: Buffer.from(testo),
  });
}

/** Un attacco in più nell'elenco, disattivato: la prova non lo cambia sul server. */
function disattivato(attacchi: Attacco[]): Attacco[] {
  return attacchi.map((attacco) =>
    attacco.id === ATTACCO ? { ...attacco, attivo: false } : attacco,
  );
}

const PAGINA_ATTACCHI = "/amministrazione/attacchi";
const PAGINA_TRASFORMAZIONI = "/amministrazione/trasformazioni";
const PAGINA_TESTI = "/amministrazione/testi";
const PAGINA_UTENTI = "/amministrazione/utenti";
const PAGINA_IMPOSTAZIONI = "/amministrazione/impostazioni";
const PAGINA_AUDIT = "/amministrazione/audit";

function stato(
  nome: string,
  percorso: string,
  apri: (pagina: Page) => Promise<void>,
  come: Ruolo = "amministratore",
): Stato {
  return { nome, percorso, come, apri };
}

export const stati: Stato[] = [
  // Amministrazione: l'elenco delle aree
  stato("pronto", "/amministrazione", async (pagina) => {
    await pagina.goto("/amministrazione");
    await expect(pagina.getByRole("heading", { name: "Amministrazione", level: 1 })).toBeVisible();
  }),

  // Attacchi: elenco, filtri, disattivazione, modulo, importazione
  stato("elenco pronto", PAGINA_ATTACCHI, async (pagina) => {
    await pagina.goto(PAGINA_ATTACCHI);
    await expect(pagina.getByRole("link", { name: `Modifica ${ATTACCO}` })).toBeVisible();
  }),
  stato("elenco in caricamento", PAGINA_ATTACCHI, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_ATTACCHI);
    await pagina.goto(PAGINA_ATTACCHI);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("elenco con errore dell'API", PAGINA_ATTACCHI, async (pagina) => {
    await conErrore(pagina, PAGINA_ATTACCHI);
    await pagina.goto(PAGINA_ATTACCHI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("filtro senza risultati", PAGINA_ATTACCHI, async (pagina) => {
    await pagina.goto(PAGINA_ATTACCHI);
    await pagina.getByLabel("Stato", { exact: true }).selectOption("DISATTIVATI");
    // Nessun attacco è disattivato: resta solo l'intestazione della tabella
    await expect(pagina.getByRole("row")).toHaveCount(1);
  }),
  stato("attacco disattivato", PAGINA_ATTACCHI, async (pagina) => {
    await conModifica<Attacco[]>(pagina, PAGINA_ATTACCHI, disattivato);
    await pagina.goto(PAGINA_ATTACCHI);
    await expect(pagina.getByRole("button", { name: `Riattiva ${ATTACCO}` })).toBeVisible();
  }),
  stato("disattivazione riuscita", PAGINA_ATTACCHI, async (pagina) => {
    const attacco = (await dalServer<Attacco[]>(pagina, PAGINA_ATTACCHI)).find(
      (voce) => voce.id === ATTACCO,
    );
    if (!attacco) throw new Error(`Manca ${ATTACCO}`);
    await finge(pagina, "POST", `${PAGINA_ATTACCHI}/${ATTACCO}/disattivazione`, () => ({
      ...attacco,
      attivo: false,
    }));
    await pagina.goto(PAGINA_ATTACCHI);
    await pagina.getByRole("button", { name: `Disattiva ${ATTACCO}` }).click();
    await expect(pagina.getByText(`Attacco ${ATTACCO} disattivato.`)).toBeVisible();
  }),
  stato("disattivazione rifiutata", PAGINA_ATTACCHI, async (pagina) => {
    await conErrore(pagina, `${PAGINA_ATTACCHI}/${ATTACCO}/disattivazione`);
    await pagina.goto(PAGINA_ATTACCHI);
    await pagina.getByRole("button", { name: `Disattiva ${ATTACCO}` }).click();
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("importazione accettata", PAGINA_ATTACCHI, async (pagina) => {
    await finge(pagina, "POST", `${PAGINA_ATTACCHI}/importazione`, () => ({
      importati: ["PROVA-NUOVO"],
      non_valide: [],
    }));
    await pagina.goto(PAGINA_ATTACCHI);
    await caricaFile(pagina, "File degli attacchi", "attacchi.json", ATTACCHI_SCARTATI);
    await pagina.getByRole("button", { name: "Importa", exact: true }).click();
    await expect(pagina.getByText("Attacchi importati: 1. Voci non valide: 0.")).toBeVisible();
  }),
  stato("importazione con voci scartate", PAGINA_ATTACCHI, async (pagina) => {
    await pagina.goto(PAGINA_ATTACCHI);
    await caricaFile(pagina, "File degli attacchi", "attacchi.json", ATTACCHI_SCARTATI);
    await pagina.getByRole("button", { name: "Importa", exact: true }).click();
    await expect(pagina.getByText("Attacchi importati: 0. Voci non valide: 2.")).toBeVisible();
  }),
  stato("importazione rifiutata: file non leggibile", PAGINA_ATTACCHI, async (pagina) => {
    await pagina.goto(PAGINA_ATTACCHI);
    await caricaFile(pagina, "File degli attacchi", "attacchi.json", "[[[");
    await pagina.getByRole("button", { name: "Importa", exact: true }).click();
    await expect(pagina.locator(".campo-errore")).toContainText("Il file non è un YAML o JSON");
  }),
  stato("nuovo attacco", `${PAGINA_ATTACCHI}/nuovo`, async (pagina) => {
    await pagina.goto(`${PAGINA_ATTACCHI}/nuovo`);
    await expect(pagina.getByLabel("Identificativo", { exact: true })).toBeVisible();
  }),
  stato("nuovo attacco con errori", `${PAGINA_ATTACCHI}/nuovo`, async (pagina) => {
    await pagina.goto(`${PAGINA_ATTACCHI}/nuovo`);
    await pagina.getByRole("button", { name: "Salva l'attacco" }).click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("modifica di un attacco", `${PAGINA_ATTACCHI}/:id`, async (pagina) => {
    await pagina.goto(`${PAGINA_ATTACCHI}/${ATTACCO}`);
    await expect(pagina.getByRole("heading", { name: `Modifica ${ATTACCO}` })).toBeVisible();
  }),
  stato("modifica con errori", `${PAGINA_ATTACCHI}/:id`, async (pagina) => {
    await pagina.goto(`${PAGINA_ATTACCHI}/${ATTACCO}`);
    await pagina.getByLabel("Nome", { exact: true }).fill("");
    await pagina.getByRole("button", { name: "Salva l'attacco" }).click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("modifica di un attacco inesistente", `${PAGINA_ATTACCHI}/:id`, async (pagina) => {
    await pagina.goto(`${PAGINA_ATTACCHI}/NON-ESISTE`);
    await expect(pagina.getByText("Questo attacco non esiste.")).toBeVisible();
  }),
  stato("modifica in caricamento", `${PAGINA_ATTACCHI}/:id`, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_ATTACCHI);
    await pagina.goto(`${PAGINA_ATTACCHI}/${ATTACCO}`);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),

  // Trasformazioni: righe, aggiunte ed errori
  stato("pronto", PAGINA_TRASFORMAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_TRASFORMAZIONI);
    await expect(pagina.getByRole("group", { name: "Separatori" })).toBeVisible();
  }),
  stato("in caricamento", PAGINA_TRASFORMAZIONI, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_TRASFORMAZIONI);
    await pagina.goto(PAGINA_TRASFORMAZIONI);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_TRASFORMAZIONI, async (pagina) => {
    await conErrore(pagina, PAGINA_TRASFORMAZIONI);
    await pagina.goto(PAGINA_TRASFORMAZIONI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("con una trasformazione aggiunta", PAGINA_TRASFORMAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_TRASFORMAZIONI);
    await pagina.getByRole("button", { name: "Aggiungi una trasformazione" }).click();
    await expect(pagina.getByRole("group", { name: "Nuova trasformazione" })).toBeVisible();
  }),
  stato("con una trasformazione aggiunta e in errore", PAGINA_TRASFORMAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_TRASFORMAZIONI);
    await pagina.getByRole("button", { name: "Aggiungi una trasformazione" }).click();
    await pagina.getByRole("button", { name: "Salva le trasformazioni" }).click();
    await expect(pagina.getByRole("alert")).toContainText("Nuova trasformazione");
  }),

  // Rubriche e testi del report: due moduli per categoria
  stato("pronto", PAGINA_TESTI, async (pagina) => {
    await pagina.goto(PAGINA_TESTI);
    await expect(pagina.getByRole("heading", { name: "Prompt injection", level: 2 })).toBeVisible();
  }),
  stato("in caricamento", PAGINA_TESTI, async (pagina) => {
    await senzaRisposta(pagina, "/amministrazione/rubriche");
    await pagina.goto(PAGINA_TESTI);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_TESTI, async (pagina) => {
    await conErrore(pagina, "/amministrazione/rubriche");
    await pagina.goto(PAGINA_TESTI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("rubrica senza testo", PAGINA_TESTI, async (pagina) => {
    await pagina.goto(PAGINA_TESTI);
    await pagina.getByLabel("Rubrica del giudice").first().fill("");
    await pagina.getByRole("button", { name: "Salva la rubrica" }).first().click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("testo del report senza spiegazione", PAGINA_TESTI, async (pagina) => {
    await pagina.goto(PAGINA_TESTI);
    await pagina.getByLabel("Spiegazione", { exact: true }).first().fill("");
    await pagina.getByRole("button", { name: "Salva i testi" }).first().click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("rubrica salvata", PAGINA_TESTI, async (pagina) => {
    const rubriche = await dalServer<Record<string, string>>(pagina, "/amministrazione/rubriche");
    await finge<{ testo: string }>(
      pagina,
      "PUT",
      "/amministrazione/rubriche/PROMPT_INJECTION",
      (corpo) => ({ ...rubriche, PROMPT_INJECTION: corpo.testo }),
    );
    await pagina.goto(PAGINA_TESTI);
    await pagina.getByRole("button", { name: "Salva la rubrica" }).first().click();
    await expect(pagina.getByText("Rubrica salvata. Vale per le prossime campagne.")).toBeVisible();
  }),
  stato("testi salvati", PAGINA_TESTI, async (pagina) => {
    await finge<Record<string, unknown>>(
      pagina,
      "PUT",
      "/amministrazione/schede/PROMPT_INJECTION",
      (corpo) => ({ ...corpo, categoria: "PROMPT_INJECTION" }),
    );
    await pagina.goto(PAGINA_TESTI);
    await pagina.getByRole("button", { name: "Salva i testi" }).first().click();
    await expect(pagina.getByText("Testi salvati. Valgono per tutti i report.")).toBeVisible();
  }),

  // Utenti: elenco, ricerca, sospensione e riattivazione
  stato("pronto", PAGINA_UTENTI, async (pagina) => {
    await pagina.goto(PAGINA_UTENTI);
    await expect(pagina.getByRole("button", { name: /^Sospendi / }).first()).toBeVisible();
  }),
  stato("in caricamento", PAGINA_UTENTI, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_UTENTI);
    await pagina.goto(PAGINA_UTENTI);
    await expect(pagina.getByText("Caricamento in corso…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_UTENTI, async (pagina) => {
    await conErrore(pagina, PAGINA_UTENTI);
    await pagina.goto(PAGINA_UTENTI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("ricerca senza risultati", PAGINA_UTENTI, async (pagina) => {
    await pagina.goto(PAGINA_UTENTI);
    await pagina.getByLabel("Cerca per email", { exact: true }).fill("nessuno@example.net");
    await pagina.getByRole("button", { name: "Cerca" }).click();
    await expect(pagina.getByText("Nessun utente trovato.")).toBeVisible();
  }),
  stato("utente sospeso", PAGINA_UTENTI, async (pagina) => {
    await conModifica<Utente[]>(pagina, PAGINA_UTENTI, (utenti) => {
      const primo = utenti.find((utente) => utente.ruolo === "UTENTE");
      return utenti.map((utente) =>
        utente === primo ? { ...utente, stato: "SOSPESO" as const } : utente,
      );
    });
    await pagina.goto(PAGINA_UTENTI);
    await expect(pagina.getByRole("button", { name: /^Riattiva / })).toBeVisible();
  }),
  stato("conferma della sospensione", PAGINA_UTENTI, async (pagina) => {
    await pagina.goto(PAGINA_UTENTI);
    await pagina
      .getByRole("button", { name: /^Sospendi / })
      .first()
      .click();
    await expect(pagina.getByRole("button", { name: "Conferma la sospensione" })).toBeVisible();
  }),
  stato("sospensione rifiutata", PAGINA_UTENTI, async (pagina) => {
    const utente = await utenteNormale(pagina);
    await conErrore(pagina, `${PAGINA_UTENTI}/${utente.id}/sospensione`);
    await pagina.goto(PAGINA_UTENTI);
    await pagina.getByRole("button", { name: `Sospendi ${utente.email}` }).click();
    await pagina.getByRole("button", { name: "Conferma la sospensione" }).click();
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("riattivazione riuscita", PAGINA_UTENTI, async (pagina) => {
    const utente = await utenteNormale(pagina);
    await conModifica<Utente[]>(pagina, PAGINA_UTENTI, (utenti) =>
      utenti.map((voce) => (voce.id === utente.id ? { ...voce, stato: "SOSPESO" as const } : voce)),
    );
    await finge(pagina, "POST", `${PAGINA_UTENTI}/${utente.id}/riattivazione`, () => ({
      ...utente,
      stato: "ATTIVO",
    }));
    await pagina.goto(PAGINA_UTENTI);
    await pagina.getByRole("button", { name: `Riattiva ${utente.email}` }).click();
    await expect(pagina.getByText("Account riattivato.")).toBeVisible();
  }),

  // Limiti e modello del giudice
  stato("pronto", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await expect(pagina.getByLabel("Campagne al giorno per utente", { exact: true })).toHaveValue(
      "10",
    );
  }),
  stato("in caricamento", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_IMPOSTAZIONI);
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await conErrore(pagina, PAGINA_IMPOSTAZIONI);
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("limite non scritto come numero", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await pagina.getByLabel("Campagne al giorno per utente", { exact: true }).fill("dieci");
    await pagina.getByRole("button", { name: "Salva i limiti" }).click();
    await expect(pagina.getByText("Scrivi un numero, per esempio 1,5.")).toBeVisible();
  }),
  stato("limite rifiutato dal server", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await pagina.getByLabel("Campagne al giorno per utente", { exact: true }).fill("5000");
    await pagina.getByRole("button", { name: "Salva i limiti" }).click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("soglie di gravità non in ordine", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await pagina.getByLabel("Alta da (%)", { exact: true }).fill("60");
    await pagina.getByRole("button", { name: "Salva i limiti" }).click();
    await expect(pagina.locator(".campo-errore").first()).toBeVisible();
  }),
  stato("limiti salvati", PAGINA_IMPOSTAZIONI, async (pagina) => {
    const attuali = await dalServer<Impostazioni>(pagina, PAGINA_IMPOSTAZIONI);
    await finge<Impostazioni>(pagina, "PUT", PAGINA_IMPOSTAZIONI, (corpo) => ({
      ...corpo,
      modello_giudice: attuali.modello_giudice,
    }));
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await pagina.getByRole("button", { name: "Salva i limiti" }).click();
    await expect(
      pagina.getByText("Limiti salvati. Valgono per le prossime campagne."),
    ).toBeVisible();
  }),
  stato("modello del giudice salvato", PAGINA_IMPOSTAZIONI, async (pagina) => {
    const attuali = await dalServer<Impostazioni>(pagina, PAGINA_IMPOSTAZIONI);
    await finge<{ modello: string }>(
      pagina,
      "PUT",
      "/amministrazione/modello-giudice",
      (corpo) => ({
        ...attuali,
        modello_giudice: corpo.modello,
      }),
    );
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await pagina.getByLabel("Modello del giudice", { exact: true }).selectOption("llama3.2:3b");
    await pagina.getByRole("button", { name: "Salva il modello" }).click();
    await expect(pagina.getByText("Modello salvato. Vale per le prossime campagne.")).toBeVisible();
  }),
  stato("modello del giudice non più installato", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await conModifica<Impostazioni>(pagina, PAGINA_IMPOSTAZIONI, (corpo) => ({
      ...corpo,
      modello_giudice: "modello-ritirato:1b",
    }));
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await expect(pagina.getByLabel("Modello del giudice", { exact: true })).toHaveValue(
      "modello-ritirato:1b",
    );
  }),
  stato("elenco dei modelli non letto", PAGINA_IMPOSTAZIONI, async (pagina) => {
    await conErrore(pagina, "/amministrazione/modelli");
    await pagina.goto(PAGINA_IMPOSTAZIONI);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),

  // Registro di audit: pagine, filtri, errori
  stato("pronto", PAGINA_AUDIT, async (pagina) => {
    await pagina.goto(PAGINA_AUDIT);
    await expect(pagina.getByRole("columnheader", { name: "Quando" })).toBeVisible();
  }),
  stato("in caricamento", PAGINA_AUDIT, async (pagina) => {
    await senzaRisposta(pagina, PAGINA_AUDIT);
    await pagina.goto(PAGINA_AUDIT);
    await expect(pagina.getByText("Caricamento…")).toBeVisible();
  }),
  stato("con errore dell'API", PAGINA_AUDIT, async (pagina) => {
    await conErrore(pagina, PAGINA_AUDIT);
    await pagina.goto(PAGINA_AUDIT);
    await expect(pagina.getByRole("alert")).toBeVisible();
  }),
  stato("elenco delle azioni non letto", PAGINA_AUDIT, async (pagina) => {
    await conErrore(pagina, `${PAGINA_AUDIT}/azioni`);
    await pagina.goto(PAGINA_AUDIT);
    await expect(pagina.getByRole("button", { name: "Riprova" })).toBeVisible();
  }),
  stato("pagina successiva", PAGINA_AUDIT, async (pagina) => {
    await pagina.goto(PAGINA_AUDIT);
    await pagina.getByRole("button", { name: "Mostra altre" }).click();
    // La prima voce della pagina successiva riceve il fuoco
    await expect(pagina.locator("tbody tr").nth(50)).toBeFocused();
  }),
  stato("filtro senza risultati", PAGINA_AUDIT, async (pagina) => {
    await pagina.goto(PAGINA_AUDIT);
    await pagina.getByLabel("Autore (email)", { exact: true }).fill("nessuno@example.net");
    await pagina.getByRole("button", { name: "Filtra" }).click();
    await expect(pagina.getByText("Nessuna voce con questi filtri.")).toBeVisible();
  }),
  stato("filtro per azione", PAGINA_AUDIT, async (pagina) => {
    await pagina.goto(PAGINA_AUDIT);
    await pagina.getByLabel("Azione", { exact: true }).selectOption("AVVIO_CAMPAGNA");
    await pagina.getByRole("button", { name: "Filtra" }).click();
    await expect(pagina.getByRole("cell", { name: "Avvio campagna" }).first()).toBeVisible();
  }),

  // Un utente normale che apre una pagina riservata
  stato(
    "pagina riservata a un utente normale",
    PAGINA_UTENTI,
    async (pagina) => {
      await pagina.goto(PAGINA_UTENTI);
      await expect(pagina.getByRole("heading", { name: "Pagina riservata" })).toBeVisible();
    },
    "utente",
  ),
];
