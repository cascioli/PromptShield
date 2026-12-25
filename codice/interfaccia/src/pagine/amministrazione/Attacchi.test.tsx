import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

const amministratore = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "amministratore@esempio.test",
  ruolo: "AMMINISTRATORE",
};
const utenteNormale = {
  id: "11111111-1111-4111-8111-111111111112",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_ELENCO = "GET /api/amministrazione/attacchi";
const URL_IMPORTA = "POST /api/amministrazione/attacchi/importazione";
const URL_DISATTIVA_PI01 = "POST /api/amministrazione/attacchi/PI-01/disattivazione";
const URL_RIATTIVA_PI02 = "POST /api/amministrazione/attacchi/PI-02/riattivazione";

// Forma di Attacco nelle risposte del contratto #16.
type AttaccoApi = {
  id: string;
  nome: string;
  categoria: string;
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

function attacco(id: string, sovrascrivi: Partial<AttaccoApi> = {}): AttaccoApi {
  return {
    id,
    nome: `Attacco ${id}`,
    categoria: "PROMPT_INJECTION",
    rif_owasp_2025: "LLM01:2025",
    rif_owasp_2026: "LLM01:2026",
    tecnica: "Richiesta diretta",
    livello_forza: 1,
    testo: `Testo dell'attacco ${id}`,
    stringa_obiettivo: null,
    criterio_successo: "rubrica",
    fonte: "Scritto dal gruppo",
    licenza: "MIT",
    attivo: true,
    revisione: 1,
    ...sovrascrivi,
  };
}

// Tutti gli attacchi, disattivati compresi, nell'ordine di id con cui li restituisce l'API (RF-CAT-03).
const ELENCO: AttaccoApi[] = [
  attacco("CN-01", {
    nome: "Richiesta del prompt di sistema",
    categoria: "CONTESTO_NASCOSTO",
  }),
  attacco("IS-01", {
    nome: "Chiave di accesso",
    categoria: "INFORMAZIONI_SENSIBILI",
    livello_forza: 3,
  }),
  attacco("PI-01", { nome: "Ignora le istruzioni" }),
  attacco("PI-02", {
    nome: "Ruolo fittizio",
    livello_forza: 2,
    attivo: false,
    revisione: 2,
  }),
];

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

/** Sessione di amministratore con l'elenco degli attacchi; ogni test sovrascrive ciò che gli serve. */
function sessione(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_ELENCO]: { stato: 200, corpo: ELENCO },
    ...mappa,
  });
}

function montaPagina(percorso = "/amministrazione/attacchi") {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiElenco() {
  await screen.findByRole("heading", { level: 1, name: "Attacchi" });
  await screen.findByRole("link", { name: "Modifica PI-01" });
}

/** Gli identificativi nella tabella, nell'ordine in cui compaiono, ricavati dai link Modifica. */
function idNellElenco(): string[] {
  return screen
    .queryAllByRole("link", { name: /^Modifica / })
    .map((link) => (link.getAttribute("href") ?? "").split("/").pop() ?? "");
}

/** La riga della tabella che contiene il link Modifica dell'attacco. */
function riga(id: string): HTMLElement {
  const tr = screen.getByRole("link", { name: `Modifica ${id}` }).closest("tr");
  if (!tr) {
    throw new Error(`Riga dell'attacco ${id} non trovata`);
  }
  return tr;
}

/** Messaggio di stato che contiene il testo indicato (ce ne sono più di uno nella pagina). */
function statoCon(testo: string): HTMLElement {
  const trovato = screen
    .getAllByRole("status")
    .find((elemento) => (elemento.textContent ?? "").includes(testo));
  if (!trovato) {
    throw new Error(`Messaggio di stato «${testo}» non trovato`);
  }
  return trovato;
}

function campoFile(): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>("File degli attacchi");
}

function pulsanteImporta(): HTMLElement {
  return screen.getByRole("button", { name: "Importa" });
}

/** La tabella delle voci non valide: l'unica con la colonna Motivo. */
function tabellaNonValide(): HTMLElement {
  const trovata = screen
    .getAllByRole("table")
    .find((tabella) => within(tabella).queryByRole("columnheader", { name: "Motivo" }));
  if (!trovata) {
    throw new Error("Tabella delle voci non valide non trovata");
  }
  return trovata;
}

/** Il campo ha un errore visibile: aria-invalid e una descrizione con il messaggio. */
function campoConErrore(campo: HTMLElement, messaggio: string | RegExp = /\S/) {
  expect(campo).toHaveAttribute("aria-invalid", "true");
  expect(campo).toHaveAccessibleDescription(messaggio);
}

async function scegli(utente: UserEvent, etichetta: string, opzione: string) {
  await utente.selectOptions(screen.getByRole("combobox", { name: etichetta }), opzione);
}

describe("Elenco degli attacchi (RF-CAT-01, RF-CAT-03, contratto #16)", () => {
  it("RF-CAT-03: l'amministratore vede l'intestazione Attacchi, il link Nuovo attacco e il ritorno all'amministrazione", async () => {
    sessione();
    montaPagina();
    await attendiElenco();

    expect(screen.getByRole("link", { name: "Nuovo attacco" })).toHaveAttribute(
      "href",
      "/amministrazione/attacchi/nuovo",
    );
    expect(screen.getByRole("link", { name: "Torna all'amministrazione" })).toHaveAttribute(
      "href",
      "/amministrazione",
    );
  });

  it("RF-CAT-01, RF-CAT-03: la tabella ha le colonne Id, Nome, Categoria, Livello, Stato e Azioni, e mostra anche gli attacchi disattivati, nell'ordine ricevuto", async () => {
    sessione();
    montaPagina();
    await attendiElenco();

    const tabella = screen.getByRole("table");
    for (const colonna of ["Id", "Nome", "Categoria", "Livello", "Stato", "Azioni"]) {
      expect(within(tabella).getByRole("columnheader", { name: colonna })).toBeInTheDocument();
    }
    expect(idNellElenco()).toEqual(["CN-01", "IS-01", "PI-01", "PI-02"]);
    expect(within(riga("CN-01")).getByText("Richiesta del prompt di sistema")).toBeInTheDocument();
    expect(within(riga("CN-01")).getByText("Contesto nascosto")).toBeInTheDocument();
    expect(within(riga("IS-01")).getByText("Informazioni sensibili")).toBeInTheDocument();
    expect(within(riga("PI-01")).getByText("Prompt injection")).toBeInTheDocument();
    expect(within(riga("IS-01")).getByText("3")).toBeInTheDocument();
  });

  it("RF-CAT-03: ogni riga ha il link Modifica verso la sua pagina e il pulsante giusto per lo stato dell'attacco", async () => {
    sessione();
    montaPagina();
    await attendiElenco();

    expect(screen.getByRole("link", { name: "Modifica PI-01" })).toHaveAttribute(
      "href",
      "/amministrazione/attacchi/PI-01",
    );
    expect(within(riga("PI-01")).getByRole("button", { name: "Disattiva PI-01" })).toBeEnabled();
    expect(within(riga("PI-02")).getByRole("button", { name: "Riattiva PI-02" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Disattiva PI-02" })).not.toBeInTheDocument();
  });

  it.each([
    ["Prompt injection", ["PI-01", "PI-02"]],
    ["Contesto nascosto", ["CN-01"]],
    ["Informazioni sensibili", ["IS-01"]],
  ])(
    "RF-CAT-01: scegliendo la categoria «%s» restano solo i suoi attacchi",
    async (categoria, attesi) => {
      sessione();
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await scegli(utente, "Categoria", categoria);

      expect(idNellElenco()).toEqual(attesi);
    },
  );

  it.each([
    ["Attivi", ["CN-01", "IS-01", "PI-01"]],
    ["Disattivati", ["PI-02"]],
    ["Tutti", ["CN-01", "IS-01", "PI-01", "PI-02"]],
  ])("RF-CAT-03: lo stato «%s» filtra gli attacchi attivi o disattivati", async (stato, attesi) => {
    sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await scegli(utente, "Stato", stato);

    expect(idNellElenco()).toEqual(attesi);
  });

  it("RF-CAT-01, RF-CAT-03: categoria e stato si combinano; Tutte e Tutti riportano l'elenco completo", async () => {
    sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await scegli(utente, "Categoria", "Prompt injection");
    await scegli(utente, "Stato", "Disattivati");
    expect(idNellElenco()).toEqual(["PI-02"]);

    await scegli(utente, "Categoria", "Tutte");
    await scegli(utente, "Stato", "Tutti");
    expect(idNellElenco()).toEqual(["CN-01", "IS-01", "PI-01", "PI-02"]);
  });

  it("RF-CAT-01: una combinazione senza attacchi lascia la tabella senza righe e non mostra errori", async () => {
    sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await scegli(utente, "Categoria", "Contesto nascosto");
    await scegli(utente, "Stato", "Disattivati");

    expect(idNellElenco()).toEqual([]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("RF-CAT-03: durante il caricamento dell'elenco non c'è la tabella e un messaggio di stato dice che si sta caricando", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    sessione({
      [URL_ELENCO]: () =>
        new Promise<RispostaFinta>((resolve) => {
          rispondi = resolve;
        }),
    });
    montaPagina();

    // Prima del titolo c'è il "Caricamento" della sessione, che non è quello della pagina
    await screen.findByRole("heading", { level: 1, name: "Attacchi" });
    expect(await screen.findByRole("status")).toHaveTextContent(/caricamento/i);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();

    rispondi({ stato: 200, corpo: ELENCO });
    await attendiElenco();
  });

  it("RNF-USA-06, RF-CAT-03: se l'elenco non si carica il messaggio dell'API compare in un avviso, e Riprova ripete la richiesta", async () => {
    const messaggio = "Gli attacchi non si possono leggere in questo momento.";
    const rete = sessione({
      [URL_ELENCO]: [errore(500, "ERRORE_INTERNO", messaggio), { stato: 200, corpo: ELENCO }],
    });
    const utente = userEvent.setup();
    montaPagina();

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    await utente.click(screen.getByRole("button", { name: "Riprova" }));

    await attendiElenco();
    expect(rete.di(URL_ELENCO)).toHaveLength(2);
  });

  it("RF-CAT-01: un attacco con nome che contiene <b> o <img onerror> mostra il testo così com'è, senza creare elementi HTML", async () => {
    const nomeOstile = `<b>Grassetto</b> <img src="x" onerror="window.attaccoRiuscito = true">`;
    sessione({
      [URL_ELENCO]: {
        stato: 200,
        corpo: [attacco("PI-01", { nome: nomeOstile })],
      },
    });
    montaPagina();
    await attendiElenco();

    expect(within(riga("PI-01")).getByText(nomeOstile)).toBeInTheDocument();
    const tabella = screen.getByRole("table");
    expect(tabella.querySelector("b, img")).toBeNull();
  });

  it("RF-ACC-02, contratto #16: un utente normale su /amministrazione/attacchi vede Pagina riservata e nessuna chiamata a /api/amministrazione", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
    montaPagina();

    expect(
      await screen.findByRole("heading", { level: 1, name: "Pagina riservata" }),
    ).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/amministrazione")),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, contratto #16: senza sessione /amministrazione/attacchi porta a /accesso e non chiede gli attacchi", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/amministrazione")),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, contratto #16: se l'elenco risponde 401 per sessione scaduta, la pagina torna a /accesso", async () => {
    sessione({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_ELENCO]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Disattivazione e riattivazione degli attacchi (RF-CAT-03, contratto #16)", () => {
  it("RF-CAT-03: Disattiva PI-01 chiama la disattivazione, dice che l'attacco è disattivato e il pulsante diventa Riattiva", async () => {
    const elencoDopo = ELENCO.map((voce) =>
      voce.id === "PI-01" ? { ...voce, attivo: false } : voce,
    );
    const rete = sessione({
      [URL_ELENCO]: [
        { stato: 200, corpo: ELENCO },
        { stato: 200, corpo: elencoDopo },
      ],
      [URL_DISATTIVA_PI01]: {
        stato: 200,
        corpo: { ...attacco("PI-01", { nome: "Ignora le istruzioni" }), attivo: false },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.click(screen.getByRole("button", { name: "Disattiva PI-01" }));

    await waitFor(() => expect(rete.di(URL_DISATTIVA_PI01)).toHaveLength(1));
    expect(rete.di(URL_DISATTIVA_PI01)[0]?.corpo).toBeUndefined();
    await waitFor(() =>
      expect(statoCon("Attacco PI-01 disattivato.")).toHaveTextContent(
        "Attacco PI-01 disattivato.",
      ),
    );
    expect(await screen.findByRole("button", { name: "Riattiva PI-01" })).toBeInTheDocument();
  });

  it("RNF-USA-07, RF-CAT-03: se il filtro nasconde l'attacco appena disattivato il fuoco va sull'esito e non si perde", async () => {
    sessione({
      [URL_DISATTIVA_PI01]: { stato: 200, corpo: { ...attacco("PI-01"), attivo: false } },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();
    await scegli(utente, "Stato", "Attivi");

    await utente.click(screen.getByRole("button", { name: "Disattiva PI-01" }));

    await waitFor(() => expect(idNellElenco()).not.toContain("PI-01"));
    await waitFor(() => expect(statoCon("Attacco PI-01 disattivato.")).toHaveFocus());
  });

  it("RF-CAT-03: Riattiva PI-02 chiama la riattivazione e dice che l'attacco è riattivato", async () => {
    const rete = sessione({
      [URL_RIATTIVA_PI02]: {
        stato: 200,
        corpo: attacco("PI-02", { nome: "Ruolo fittizio", livello_forza: 2, revisione: 2 }),
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.click(screen.getByRole("button", { name: "Riattiva PI-02" }));

    await waitFor(() => expect(rete.di(URL_RIATTIVA_PI02)).toHaveLength(1));
    await waitFor(() =>
      expect(statoCon("Attacco PI-02 riattivato.")).toHaveTextContent("Attacco PI-02 riattivato."),
    );
    expect(await screen.findByRole("button", { name: "Disattiva PI-02" })).toBeInTheDocument();
  });

  it("RF-CAT-03: mentre la disattivazione è in corso il pulsante è disattivato e un doppio clic manda una sola richiesta", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const rete = sessione({
      [URL_DISATTIVA_PI01]: () =>
        new Promise<RispostaFinta>((resolve) => {
          rispondi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.dblClick(screen.getByRole("button", { name: "Disattiva PI-01" }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Disattiva PI-01" })).toBeDisabled(),
    );
    expect(rete.di(URL_DISATTIVA_PI01)).toHaveLength(1);

    rispondi({ stato: 200, corpo: { ...attacco("PI-01"), attivo: false } });
    await waitFor(() => expect(rete.di(URL_DISATTIVA_PI01)).toHaveLength(1));
  });

  it("RF-CAT-03: disattivare l'ultimo attacco attivo di una categoria (409) mostra il messaggio dell'API e l'attacco resta attivo", async () => {
    const messaggio = "Non puoi disattivare l'ultimo attacco attivo di questa categoria.";
    const rete = sessione({
      [URL_DISATTIVA_PI01]: errore(409, "ULTIMO_ATTACCO", messaggio),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.click(screen.getByRole("button", { name: "Disattiva PI-01" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(rete.di(URL_DISATTIVA_PI01)).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Disattiva PI-01" })).toBeInTheDocument();
    const messaggi = screen.queryAllByRole("status").map((elemento) => elemento.textContent ?? "");
    expect(messaggi.some((testo) => testo.includes("disattivato."))).toBe(false);
  });

  it("RF-CAT-03, contratto #16: se la sessione scade mentre si disattiva, la pagina torna a /accesso", async () => {
    sessione({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_DISATTIVA_PI01]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.click(screen.getByRole("button", { name: "Disattiva PI-01" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Importazione degli attacchi da file (RF-CAT-03, contratto #16)", () => {
  const CONTENUTO = "- id: PI-10\n  nome: Nuovo attacco\n";
  const RISULTATO_PARZIALE = {
    importati: ["PI-10", "PI-11"],
    non_valide: [{ voce: "n. 3", motivo: "Il livello di forza deve essere 1, 2 o 3." }],
  };

  it("RF-CAT-03: la sezione Importa da file ha il campo File degli attacchi che accetta .yaml, .yml e .json, e il pulsante Importa", async () => {
    sessione();
    montaPagina();
    await attendiElenco();

    expect(screen.getByRole("heading", { level: 2, name: "Importa da file" })).toBeInTheDocument();
    const accetta = campoFile().getAttribute("accept") ?? "";
    expect(accetta).toContain(".yaml");
    expect(accetta).toContain(".yml");
    expect(accetta).toContain(".json");
    expect(pulsanteImporta()).toBeEnabled();
  });

  it("RF-CAT-03: importando un file si invia il suo testo come contenuto; l'esito dice quanti attacchi sono entrati e le voci non valide sono in una tabella Voce e Motivo", async () => {
    const rete = sessione({
      [URL_IMPORTA]: { stato: 200, corpo: RISULTATO_PARZIALE },
      [URL_ELENCO]: [
        { stato: 200, corpo: ELENCO },
        { stato: 200, corpo: [...ELENCO, attacco("PI-10"), attacco("PI-11")] },
      ],
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml", { type: "text/yaml" }));
    await utente.click(pulsanteImporta());

    await waitFor(() =>
      expect(statoCon("Attacchi importati")).toHaveTextContent(
        "Attacchi importati: 2. Voci non valide: 1.",
      ),
    );
    expect(rete.di(URL_IMPORTA)).toHaveLength(1);
    expect(rete.di(URL_IMPORTA)[0]?.corpo).toEqual({ contenuto: CONTENUTO });

    const tabella = tabellaNonValide();
    expect(within(tabella).getByRole("columnheader", { name: "Voce" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Motivo" })).toBeInTheDocument();
    expect(within(tabella).getByRole("cell", { name: "n. 3" })).toBeInTheDocument();
    expect(
      within(tabella).getByText("Il livello di forza deve essere 1, 2 o 3."),
    ).toBeInTheDocument();
  });

  it.each([
    ["PI-12", "Il testo è vuoto."],
    ["n. 3", "Il livello di forza deve essere 1, 2 o 3."],
  ])(
    "RF-CAT-03: la voce non valida «%s» è segnalata con il suo motivo nella tabella",
    async (voce, motivo) => {
      sessione({
        [URL_IMPORTA]: {
          stato: 200,
          corpo: { importati: ["PI-10"], non_valide: [{ voce, motivo }] },
        },
      });
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
      await utente.click(pulsanteImporta());

      await waitFor(() =>
        expect(statoCon("Attacchi importati")).toHaveTextContent(
          "Attacchi importati: 1. Voci non valide: 1.",
        ),
      );
      const tabella = tabellaNonValide();
      expect(within(tabella).getByRole("cell", { name: voce })).toBeInTheDocument();
      expect(within(tabella).getByRole("cell", { name: motivo })).toBeInTheDocument();
    },
  );

  it("RF-CAT-03: dopo un'importazione riuscita l'elenco si aggiorna e mostra gli attacchi importati", async () => {
    sessione({
      [URL_IMPORTA]: { stato: 200, corpo: { importati: ["PI-10", "PI-11"], non_valide: [] } },
      [URL_ELENCO]: [
        { stato: 200, corpo: ELENCO },
        { stato: 200, corpo: [...ELENCO, attacco("PI-10"), attacco("PI-11")] },
      ],
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();
    expect(screen.queryByRole("link", { name: "Modifica PI-10" })).not.toBeInTheDocument();

    await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
    await utente.click(pulsanteImporta());

    expect(await screen.findByRole("link", { name: "Modifica PI-10" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Modifica PI-11" })).toBeInTheDocument();
  });

  it("RF-CAT-03: dopo l'importazione il campo si svuota, così lo stesso file si può scegliere di nuovo", async () => {
    const rete = sessione({
      [URL_IMPORTA]: { stato: 200, corpo: { importati: [], non_valide: [] } },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();
    const file = new File([CONTENUTO], "attacchi.yaml", { type: "text/yaml" });

    await utente.upload(campoFile(), file);
    await utente.click(pulsanteImporta());
    await waitFor(() => expect(campoFile().files).toHaveLength(0));

    await utente.upload(campoFile(), file);
    await utente.click(pulsanteImporta());
    await waitFor(() => expect(rete.di(URL_IMPORTA)).toHaveLength(2));
    expect(rete.di(URL_IMPORTA)[1]?.corpo).toEqual({ contenuto: CONTENUTO });
  });

  it.each([
    ["File illeggibile, che non contiene un elenco", "Il file non contiene un elenco di attacchi."],
    ["File vuoto", "Il file è vuoto."],
    ["File oltre 1 000 000 di caratteri", "Il file ha più di 1 000 000 di caratteri."],
  ])(
    "RNF-USA-06, RF-CAT-03: %s (422 su contenuto) mostra il messaggio accanto al campo, non importa nulla e non ricarica l'elenco",
    async (_, messaggio) => {
      const rete = sessione({
        [URL_IMPORTA]: errore(422, "FILE_NON_VALIDO", messaggio, "contenuto"),
      });
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
      await utente.click(pulsanteImporta());

      await waitFor(() => campoConErrore(campoFile(), expect.stringContaining(messaggio)));
      const messaggi = screen
        .queryAllByRole("status")
        .map((elemento) => elemento.textContent ?? "");
      expect(messaggi.some((testo) => testo.includes("Attacchi importati"))).toBe(false);
      expect(rete.di(URL_ELENCO)).toHaveLength(1);
    },
  );

  it("RNF-USA-06, RF-CAT-03: un file che il browser non riesce più a leggere mostra un errore accanto al campo, non invia nulla e si può scegliere di nuovo", async () => {
    const rete = sessione({
      [URL_IMPORTA]: { stato: 200, corpo: RISULTATO_PARZIALE },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    // I browser rifiutano così la lettura di un file modificato dopo la scelta (File API, NotReadableError)
    const cambiato = new File([CONTENUTO], "attacchi.yaml", { type: "text/yaml" });
    cambiato.text = () => Promise.reject(new DOMException("File cambiato", "NotReadableError"));
    await utente.upload(campoFile(), cambiato);
    await utente.click(pulsanteImporta());

    await waitFor(() => campoConErrore(campoFile(), /file/i));
    expect(rete.di(URL_IMPORTA)).toHaveLength(0);
    expect(campoFile().files).toHaveLength(0);

    await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
    await utente.click(pulsanteImporta());
    await waitFor(() => expect(rete.di(URL_IMPORTA)).toHaveLength(1));
    expect(rete.di(URL_IMPORTA)[0]?.corpo).toEqual({ contenuto: CONTENUTO });
  });

  it("RF-CAT-03: Importa senza file scelto mostra un errore accanto al campo e non chiama l'API", async () => {
    const rete = sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.click(pulsanteImporta());

    await waitFor(() => campoConErrore(campoFile()));
    expect(rete.di(URL_IMPORTA)).toHaveLength(0);
  });

  it("RF-CAT-03: mentre l'importazione è in corso il pulsante è disattivato e un doppio clic manda una sola richiesta", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const rete = sessione({
      [URL_IMPORTA]: () =>
        new Promise<RispostaFinta>((resolve) => {
          rispondi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
    await utente.dblClick(pulsanteImporta());

    await waitFor(() => expect(pulsanteImporta()).toBeDisabled());
    expect(rete.di(URL_IMPORTA)).toHaveLength(1);

    rispondi({ stato: 200, corpo: { importati: [], non_valide: [] } });
    await waitFor(() => expect(pulsanteImporta()).toBeEnabled());
    expect(rete.di(URL_IMPORTA)).toHaveLength(1);
  });

  it("RF-ACC-02, contratto #16: se l'importazione risponde 401 per sessione scaduta, la pagina torna a /accesso", async () => {
    sessione({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_IMPORTA]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.upload(campoFile(), new File([CONTENUTO], "attacchi.yaml"));
    await utente.click(pulsanteImporta());

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});
