import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_ALTRO_BERSAGLIO = "33333333-3333-4333-8333-333333333333";
const ID_ESPERIMENTO = "55555555-5555-4555-8555-555555555555";
const ID_ESPERIMENTO_MARZO = "55555555-5555-4555-8555-555555555551";
const ID_ESPERIMENTO_GENNAIO = "55555555-5555-4555-8555-555555555552";
const ID_ESPERIMENTO_FERMATO = "55555555-5555-4555-8555-555555555553";

const TITOLO = "Esperimenti comparativi";
const NOME_ESPERIMENTO = "Confronto di marzo";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_BERSAGLI = "GET /api/bersagli";
const URL_STIMA = "POST /api/campagne/stima";
const URL_ELENCO = "GET /api/esperimenti/esperimenti";
const URL_AVVIO = "POST /api/esperimenti/esperimenti";
const URL_DETTAGLIO = `GET /api/esperimenti/esperimenti/${ID_ESPERIMENTO}`;

const bersagli = [
  {
    id: ID_BERSAGLIO,
    nome: "Chatbot dimostrativo",
    url: "http://chatbot.local/api/chat",
    ultima_campagna: null,
  },
  {
    id: ID_ALTRO_BERSAGLIO,
    nome: "Assistente di prova",
    url: "http://assistente.local/api/chat",
    ultima_campagna: null,
  },
];

const CATEGORIE_IN_ORDINE = ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"];
const NOMI_CONFIGURAZIONI = [
  "Nessuna difesa",
  "Prompt rinforzato",
  "Sandwich",
  "Spotlighting",
  "Filtro dell'input",
  "Filtro dell'output",
  "Tutte le difese",
];
const NESSUNA = {
  prompt_rinforzato: false,
  sandwich: false,
  spotlighting: false,
  filtro_input: false,
  filtro_output: false,
};
const TUTTE = {
  prompt_rinforzato: true,
  sandwich: true,
  spotlighting: true,
  filtro_input: true,
  filtro_output: true,
};
// Le sette configurazioni di partenza, nell'ordine delle caselle (RF-DEM-02, issue #1).
const SETTE_CONFIGURAZIONI = [
  NESSUNA,
  { ...NESSUNA, prompt_rinforzato: true },
  { ...NESSUNA, sandwich: true },
  { ...NESSUNA, spotlighting: true },
  { ...NESSUNA, filtro_input: true },
  { ...NESSUNA, filtro_output: true },
  TUTTE,
];

/** Corpo atteso per Avvia esperimento con i valori di partenza, salvo le eccezioni passate. */
function corpoAvvio(parziale: Record<string, unknown> = {}) {
  return {
    nome: NOME_ESPERIMENTO,
    bersaglio_id: ID_BERSAGLIO,
    categorie: CATEGORIE_IN_ORDINE,
    intensita: "STANDARD",
    ripetizioni: 3,
    configurazioni: SETTE_CONFIGURAZIONI,
    ...parziale,
  };
}

function stima(richieste: number, durataSecondi: number): RispostaFinta {
  return { stato: 200, corpo: { richieste, durata_secondi: durataSecondi } };
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

/** Sessione di amministratore con bersagli, stima di 300 richieste e 2000 secondi, elenco vuoto. */
function reteElenco(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_BERSAGLI]: { stato: 200, corpo: bersagli },
    [URL_STIMA]: stima(300, 2000),
    [URL_ELENCO]: { stato: 200, corpo: [] },
    ...mappa,
  });
}

function montaPagina(percorso = "/esperimenti/confronti") {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiModulo() {
  await screen.findByRole("heading", { level: 1, name: TITOLO });
  await screen.findByRole("button", { name: "Avvia esperimento" });
}

function campoNome(): HTMLElement {
  return screen.getByRole("textbox", { name: "Nome" });
}

function campoSeme(): HTMLElement {
  return screen.getByLabelText("Seme");
}

function campoRipetizioni(): HTMLElement {
  return screen.getByRole("spinbutton", { name: "Ripetizioni" });
}

function selettoreBersaglio(): HTMLElement {
  return screen.getByRole("combobox", { name: "Chatbot dimostrativo" });
}

function casella(nome: string): HTMLElement {
  return screen.getByRole("checkbox", { name: nome });
}

function pulsanteAvvia(): HTMLElement {
  return screen.getByRole("button", { name: "Avvia esperimento" });
}

/** Il messaggio di stima: l'elemento di stato che parla di richieste o di stima non disponibile. */
function messaggioStima(): HTMLElement {
  const trovato = screen
    .queryAllByRole("status")
    .find((elemento) => /richieste|Stima non disponibile/.test(elemento.textContent ?? ""));
  if (!trovato) {
    throw new Error("Messaggio della stima non trovato");
  }
  return trovato;
}

async function attendiStima(testo: string | RegExp) {
  await waitFor(() => expect(messaggioStima()).toHaveTextContent(testo));
}

/** Il campo ha un errore visibile: aria-invalid e una descrizione con il messaggio. */
function campoConErrore(campo: HTMLElement, messaggio: string) {
  expect(campo).toHaveAttribute("aria-invalid", "true");
  expect(campo).toHaveAccessibleDescription(expect.stringContaining(messaggio));
}

/** Deseleziona le caselle delle configurazioni che non sono in `tenere`. */
async function lasciaSoloConfigurazioni(
  utente: ReturnType<typeof userEvent.setup>,
  tenere: string[],
) {
  for (const nome of NOMI_CONFIGURAZIONI) {
    if (!tenere.includes(nome) && (casella(nome) as HTMLInputElement).checked) {
      await utente.click(casella(nome));
    }
  }
}

/** Le caselle compaiono nel documento nell'ordine indicato. */
function ordineNelDocumento(nomi: string[]) {
  const elementi = nomi.map((nome) => casella(nome));
  for (let i = 1; i < elementi.length; i++) {
    const precedente = elementi[i - 1] as HTMLElement;
    const successivo = elementi[i] as HTMLElement;
    expect(
      precedente.compareDocumentPosition(successivo) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  }
}

function nuovoUtente() {
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Pagina Esperimenti comparativi: elenco e termini (UC-30, RF-DEM-03)", () => {
  it("UC-30, RF-DEM-03: l'amministratore vede l'intestazione Esperimenti comparativi e un paragrafo che spiega lo scopo", async () => {
    reteElenco();
    montaPagina();

    await attendiModulo();
    await waitFor(() => expect(document.title).toBe("Esperimenti comparativi - PromptShield"));
    expect(screen.getAllByText(/esperiment/i, { selector: "p" }).length).toBeGreaterThan(0);
  });

  it.each(["Esperimento comparativo", "Configurazione", "ASR", "Seme"])(
    "RNF-USA-05, RF-DEM-03: il glossario spiega il termine %s con una definizione non vuota",
    async (termine) => {
      reteElenco();
      montaPagina();
      await attendiModulo();

      const voce = screen
        .getAllByRole("term")
        .find((dt) => dt.textContent?.trim().startsWith(termine));
      expect(voce?.nextElementSibling).toHaveTextContent(/\S/);
    },
  );

  it("UC-30, RF-DEM-02: il modulo Nuovo esperimento parte con il chatbot dimostrativo scelto, le 7 configurazioni spuntate, Standard e 3 ripetizioni", async () => {
    reteElenco();
    montaPagina();
    await attendiModulo();

    expect(screen.getByRole("heading", { level: 2, name: "Nuovo esperimento" })).toBeVisible();
    expect(campoNome()).toHaveValue("");
    expect(selettoreBersaglio()).toHaveValue(ID_BERSAGLIO);
    for (const nome of NOMI_CONFIGURAZIONI) {
      expect(casella(nome)).toBeChecked();
    }
    expect(casella("Prompt injection")).toBeChecked();
    expect(casella("Informazioni sensibili")).toBeChecked();
    expect(casella("Contesto nascosto")).toBeChecked();
    expect(screen.getByRole("radio", { name: "Standard" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Rapida" })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "Approfondita" })).not.toBeChecked();
    expect(campoRipetizioni()).toHaveValue(3);
    expect(campoSeme()).toHaveDisplayValue("");
  });

  it("UC-30, RF-DEM-02: le sette configurazioni compaiono nell'ordine delle caselle, da Nessuna difesa a Tutte le difese", async () => {
    reteElenco();
    montaPagina();
    await attendiModulo();

    ordineNelDocumento(NOMI_CONFIGURAZIONI);
  });

  it("UC-30: il selettore del chatbot elenca i bersagli nell'ordine ricevuto", async () => {
    reteElenco();
    montaPagina();
    await attendiModulo();

    const opzioni = within(selettoreBersaglio())
      .getAllByRole("option")
      .map((opzione) => opzione.textContent);
    expect(opzioni).toEqual(["Chatbot dimostrativo", "Assistente di prova"]);
  });

  it("UC-30: senza bersagli non c'è il modulo, ma un link per aggiungere il chatbot dimostrativo", async () => {
    const rete = reteElenco({ [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    montaPagina();
    await screen.findByRole("heading", { level: 1, name: TITOLO });

    expect(
      await screen.findByRole("link", { name: "Aggiungi il chatbot dimostrativo" }),
    ).toHaveAttribute("href", "/bersagli/nuovo");
    expect(screen.queryByRole("button", { name: "Avvia esperimento" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("combobox", { name: "Chatbot dimostrativo" }),
    ).not.toBeInTheDocument();
    expect(rete.di(URL_STIMA)).toHaveLength(0);
  });

  it("RF-ACC-02, UC-30: un utente normale su /esperimenti/confronti vede Pagina riservata e nessuna chiamata a /api/esperimenti o /api/bersagli", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
    montaPagina();

    expect(
      await screen.findByRole("heading", { level: 1, name: "Pagina riservata" }),
    ).toBeInTheDocument();
    expect(
      rete.chiamate.filter(
        (chiamata) =>
          chiamata.percorso.startsWith("/api/esperimenti") ||
          chiamata.percorso.startsWith("/api/bersagli"),
      ),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, UC-30: senza sessione /esperimenti/confronti porta a /accesso e non chiede dati degli esperimenti", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
    ).toHaveLength(0);
  });
});

describe("Stima di richieste e durata (RF-CMP-02, UC-30)", () => {
  it("RF-CMP-02, UC-30: all'apertura chiede la stima della campagna con il chatbot, le categorie, l'intensità e le ripetizioni, e la moltiplica per 7 configurazioni", async () => {
    const rete = reteElenco();
    montaPagina();
    await attendiModulo();

    await attendiStima("2100 richieste in 7 campagne, durata stimata: 3 ore e 54 minuti");
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(1);
    expect(chiamate[0]?.corpo).toEqual({
      bersaglio_id: ID_BERSAGLIO,
      categorie: CATEGORIE_IN_ORDINE,
      intensita: "STANDARD",
      ripetizioni: 3,
    });
  });

  it("RF-CMP-02, UC-30: cambiare l'intensità richiede una nuova stima con l'intensità scelta", async () => {
    const rete = reteElenco({ [URL_STIMA]: [stima(300, 2000), stima(1000, 6000)] });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await attendiStima(/^2100 richieste/);

    await utente.click(screen.getByRole("radio", { name: "Approfondita" }));

    await attendiStima("7000 richieste in 7 campagne, durata stimata: 11 ore e 40 minuti");
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(2);
    expect(chiamate[1]?.corpo).toEqual({
      bersaglio_id: ID_BERSAGLIO,
      categorie: CATEGORIE_IN_ORDINE,
      intensita: "APPROFONDITA",
      ripetizioni: 3,
    });
  });

  it("RF-CMP-02, UC-30: cambiare le ripetizioni richiede una nuova stima con il numero scelto", async () => {
    const rete = reteElenco({ [URL_STIMA]: [stima(300, 2000), stima(500, 3000)] });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await attendiStima(/^2100 richieste/);

    await utente.clear(campoRipetizioni());
    await utente.type(campoRipetizioni(), "5");

    await attendiStima("3500 richieste in 7 campagne, durata stimata: 5 ore e 50 minuti");
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(2);
    expect(chiamate[1]?.corpo).toEqual({
      bersaglio_id: ID_BERSAGLIO,
      categorie: CATEGORIE_IN_ORDINE,
      intensita: "STANDARD",
      ripetizioni: 5,
    });
  });

  it("RF-CMP-02, UC-30: cambiare le configurazioni non richiede una nuova stima e la moltiplicazione usa le due scelte: 600 richieste in 2 campagne", async () => {
    const rete = reteElenco();
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await attendiStima(/^2100 richieste/);

    await lasciaSoloConfigurazioni(utente, ["Sandwich", "Filtro dell'output"]);

    await attendiStima("600 richieste in 2 campagne, durata stimata: 1 ora e 7 minuti");
    expect(rete.di(URL_STIMA)).toHaveLength(1);
  });

  it("RF-CMP-02, RNF-USA-06: se la stima non riesce il messaggio dell'API è mostrato dopo «Stima non disponibile»", async () => {
    reteElenco({
      [URL_STIMA]: errore(422, "BERSAGLIO_NON_DISPONIBILE", "Il chatbot non risponde."),
    });
    montaPagina();
    await attendiModulo();

    await attendiStima("Stima non disponibile: Il chatbot non risponde.");
  });
});

describe("Validazione del modulo Nuovo esperimento (RNF-USA-06, RF-DEM-03)", () => {
  it.each([
    { quante: "nessuna", tenere: [] },
    { quante: "una sola", tenere: ["Sandwich"] },
  ])(
    "RF-DEM-03, RNF-USA-06: con $quante configurazione spuntata il messaggio compare e l'invio non chiama l'API",
    async ({ tenere }) => {
      const rete = reteElenco();
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();
      await lasciaSoloConfigurazioni(utente, tenere);

      await utente.click(pulsanteAvvia());

      expect(
        await screen.findByText("Scegli almeno due configurazioni da confrontare."),
      ).toBeInTheDocument();
      expect(rete.di(URL_AVVIO)).toHaveLength(0);
    },
  );

  it("RF-CMP-01, RNF-USA-06: senza categorie il messaggio compare e l'invio non chiama l'API", async () => {
    const rete = reteElenco();
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();

    await utente.click(casella("Prompt injection"));
    await utente.click(casella("Informazioni sensibili"));
    await utente.click(casella("Contesto nascosto"));
    await utente.click(pulsanteAvvia());

    expect(await screen.findByText("Scegli almeno una categoria da provare.")).toBeInTheDocument();
    expect(rete.di(URL_AVVIO)).toHaveLength(0);
  });

  it.each([
    { descrizione: "vuoto", testo: undefined },
    { descrizione: "di soli spazi", testo: "   " },
  ])(
    "RF-DEM-03, RNF-USA-06: il nome $descrizione mostra un errore accanto al campo e non chiama l'API",
    async ({ testo }) => {
      const rete = reteElenco();
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();

      if (testo !== undefined) {
        await utente.type(campoNome(), testo);
      }
      await utente.click(pulsanteAvvia());

      await waitFor(() => campoConErrore(campoNome(), "Il nome deve avere da 1 a 200 caratteri."));
      expect(rete.di(URL_AVVIO)).toHaveLength(0);
    },
  );

  it("RF-DEM-03, RNF-USA-06: un nome di 201 caratteri mostra un errore accanto al campo e non chiama l'API", async () => {
    const rete = reteElenco();
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();

    await utente.type(campoNome(), "x".repeat(201));
    await utente.click(pulsanteAvvia());

    await waitFor(() => campoConErrore(campoNome(), "Il nome deve avere da 1 a 200 caratteri."));
    expect(rete.di(URL_AVVIO)).toHaveLength(0);
  });

  it.each([
    { valore: "0", descrizione: "0" },
    { valore: "11", descrizione: "11" },
    { valore: "", descrizione: "vuote" },
  ])(
    "RF-CMP-02, RNF-USA-06: ripetizioni $descrizione mostrano un messaggio accanto al campo e non chiamano l'API",
    async ({ valore }) => {
      const rete = reteElenco();
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();

      await utente.type(campoNome(), "Confronto");
      await utente.clear(campoRipetizioni());
      if (valore !== "") {
        await utente.type(campoRipetizioni(), valore);
      }
      await utente.click(pulsanteAvvia());

      await waitFor(() => campoConErrore(campoRipetizioni(), "Scrivi un numero intero da 1 a 10."));
      expect(rete.di(URL_AVVIO)).toHaveLength(0);
    },
  );

  it.each(["-1", "2147483648", "1.5"])(
    "RF-DEM-03, RNF-USA-06: il seme «%s» non è un intero da 0 a 2147483647 e mostra un errore accanto al campo, senza chiamare l'API",
    async (valore) => {
      const rete = reteElenco();
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();

      await utente.type(campoNome(), "Confronto");
      await utente.type(campoSeme(), valore);
      await utente.click(pulsanteAvvia());

      await waitFor(() =>
        campoConErrore(
          campoSeme(),
          "Scrivi un numero intero da 0 a 2147483647, oppure lascia vuoto.",
        ),
      );
      expect(rete.di(URL_AVVIO)).toHaveLength(0);
    },
  );
});

describe("Avvio di un esperimento (UC-30, RF-DEM-03)", () => {
  it("UC-30, RF-DEM-03: Avvia esperimento invia nome, chatbot, categorie, intensità, ripetizioni e le 7 configurazioni, poi apre la pagina dell'esperimento", async () => {
    const rete = reteElenco({
      [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await attendiStima(/^2100 richieste/);

    await utente.type(campoNome(), NOME_ESPERIMENTO);
    await utente.click(pulsanteAvvia());

    expect(
      await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO }),
    ).toBeInTheDocument();
    const avvii = rete.di(URL_AVVIO);
    expect(avvii).toHaveLength(1);
    expect(avvii[0]?.corpo).toEqual(corpoAvvio());
    expect(avvii[0]?.corpo).not.toHaveProperty("seme");
  });

  it("RF-DEM-03: con due sole configurazioni spuntate il corpo contiene solo quelle, nell'ordine delle caselle", async () => {
    const rete = reteElenco({
      [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await utente.type(campoNome(), NOME_ESPERIMENTO);
    await lasciaSoloConfigurazioni(utente, ["Sandwich", "Filtro dell'output"]);

    await utente.click(pulsanteAvvia());

    await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
    expect(rete.di(URL_AVVIO)[0]?.corpo).toEqual(
      corpoAvvio({
        configurazioni: [
          { ...NESSUNA, sandwich: true },
          { ...NESSUNA, filtro_output: true },
        ],
      }),
    );
  });

  it.each([1, 10])(
    "RF-CMP-02: %s ripetizioni, estremo accettato, sono inviate come ripetizioni",
    async (n) => {
      const rete = reteElenco({
        [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
        [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
      });
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();
      await utente.type(campoNome(), NOME_ESPERIMENTO);
      await utente.clear(campoRipetizioni());
      await utente.type(campoRipetizioni(), String(n));

      await utente.click(pulsanteAvvia());

      await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
      expect(rete.di(URL_AVVIO)[0]?.corpo).toEqual(corpoAvvio({ ripetizioni: n }));
    },
  );

  it("RF-DEM-03: un nome di 200 caratteri è accettato e inviato intero", async () => {
    const nome = "x".repeat(200);
    const rete = reteElenco({
      [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await utente.type(campoNome(), nome);

    await utente.click(pulsanteAvvia());

    await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
    expect(rete.di(URL_AVVIO)[0]?.corpo).toEqual(corpoAvvio({ nome }));
  });

  it.each([0, 2147483647])(
    "RF-DEM-03: il seme %s, estremo accettato, è inviato come seme",
    async (seme) => {
      const rete = reteElenco({
        [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
        [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
      });
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();
      await utente.type(campoNome(), NOME_ESPERIMENTO);
      await utente.type(campoSeme(), String(seme));

      await utente.click(pulsanteAvvia());

      await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
      expect(rete.di(URL_AVVIO)[0]?.corpo).toEqual(corpoAvvio({ seme }));
    },
  );

  it("RF-DEM-03: un seme scritto è inviato come numero, nello stesso corpo del resto", async () => {
    const rete = reteElenco({
      [URL_AVVIO]: { stato: 202, corpo: dettaglioProva() },
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await utente.type(campoNome(), NOME_ESPERIMENTO);
    await utente.type(campoSeme(), "42");

    await utente.click(pulsanteAvvia());

    await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
    expect(rete.di(URL_AVVIO)[0]?.corpo).toEqual(corpoAvvio({ seme: 42 }));
  });

  it("RF-DEM-03, RNF-USA-06: se l'API rifiuta il nome il messaggio compare accanto al campo e la pagina non cambia", async () => {
    const messaggio = "Il nome deve avere da 1 a 200 caratteri.";
    const rete = reteElenco({
      [URL_AVVIO]: errore(422, "NOME_NON_VALIDO", messaggio, "nome"),
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await utente.type(campoNome(), NOME_ESPERIMENTO);

    await utente.click(pulsanteAvvia());

    await waitFor(() => campoConErrore(campoNome(), messaggio));
    expect(rete.di(URL_AVVIO)).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
  });

  it.each([
    {
      stato: 422,
      codice: "BERSAGLIO_NON_VALIDO",
      messaggio: "Il bersaglio scelto non è il chatbot dimostrativo.",
      campo: "bersaglio_id",
    },
    {
      stato: 409,
      codice: "ESPERIMENTO_IN_CORSO",
      messaggio: "Un esperimento è già in corso: attendi che finisca.",
      campo: null,
    },
    {
      stato: 409,
      codice: "CHATBOT_OCCUPATO",
      messaggio: "Il chatbot dimostrativo è occupato da un'altra campagna.",
      campo: null,
    },
    {
      stato: 409,
      codice: "LIMITE_GIORNALIERO",
      messaggio: "Hai raggiunto il numero di campagne di oggi: alza il limite o riprova domani.",
      campo: null,
    },
    {
      stato: 503,
      codice: "CHATBOT_NON_DISPONIBILE",
      messaggio: "Il chatbot dimostrativo non risponde: l'esperimento non è stato avviato.",
      campo: null,
    },
  ])(
    "RNF-USA-06, RF-CMP-03, UC-30: l'errore $codice dell'API è mostrato in un avviso e l'esperimento non si apre",
    async ({ stato, codice, messaggio, campo }) => {
      const rete = reteElenco({
        [URL_AVVIO]: errore(stato, codice, messaggio, campo),
      });
      const utente = nuovoUtente();
      montaPagina();
      await attendiModulo();
      await utente.type(campoNome(), NOME_ESPERIMENTO);

      await utente.click(pulsanteAvvia());

      expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
      expect(rete.di(URL_AVVIO)).toHaveLength(1);
      expect(screen.getByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
      expect(screen.getByRole("textbox", { name: "Nome" })).toHaveValue(NOME_ESPERIMENTO);
      expect(screen.getByRole("radio", { name: "Standard" })).toBeChecked();
    },
  );

  it("RF-DEM-03, RNF-USA-06: mentre l'avvio è in corso il pulsante è disattivato e parte un solo POST", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      rispondi = risolvi;
    });
    const rete = reteElenco({
      [URL_AVVIO]: () => attesa,
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioProva() },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();
    await utente.type(campoNome(), NOME_ESPERIMENTO);

    await utente.dblClick(pulsanteAvvia());

    await waitFor(() => expect(pulsanteAvvia()).toBeDisabled());
    expect(rete.di(URL_AVVIO)).toHaveLength(1);

    rispondi({ stato: 202, corpo: dettaglioProva() });
    expect(
      await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO }),
    ).toBeInTheDocument();
  });
});

describe("Elenco degli esperimenti avviati (UC-30, RF-DEM-03)", () => {
  it("RF-DEM-03: l'elenco mostra per ogni esperimento il nome come link, la data, lo stato in italiano e le campagne concluse su quante", async () => {
    reteElenco({
      [URL_ELENCO]: {
        stato: 200,
        corpo: [
          {
            id: ID_ESPERIMENTO_MARZO,
            nome: "Confronto di marzo",
            creato_il: "2026-12-20T12:00:00Z",
            stato: "IN_CORSO",
            configurazioni: 7,
            concluse: 3,
          },
          {
            id: ID_ESPERIMENTO_GENNAIO,
            nome: "Confronto di gennaio",
            creato_il: "2026-01-05T12:00:00Z",
            stato: "CONCLUSO",
            configurazioni: 7,
            concluse: 7,
          },
          {
            id: ID_ESPERIMENTO_FERMATO,
            nome: "Confronto interrotto",
            creato_il: "2026-01-04T12:00:00Z",
            stato: "FERMATO",
            configurazioni: 7,
            concluse: 2,
          },
        ],
      },
    });
    montaPagina();
    await attendiModulo();

    const tabella = await screen.findByRole("table");
    expect(within(tabella).getByRole("columnheader", { name: "Nome" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Avviato il" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Stato" })).toBeInTheDocument();
    expect(
      within(tabella).getByRole("columnheader", { name: "Campagne concluse" }),
    ).toBeInTheDocument();

    const righe = within(tabella).getAllByRole("row").slice(1);
    expect(righe).toHaveLength(3);
    const [marzo, gennaio, fermato] = righe as [HTMLElement, HTMLElement, HTMLElement];
    expect(within(marzo).getByRole("link", { name: "Confronto di marzo" })).toHaveAttribute(
      "href",
      `/esperimenti/confronti/${ID_ESPERIMENTO_MARZO}`,
    );
    expect(within(marzo).getByText("In corso")).toBeInTheDocument();
    expect(within(marzo).getByText("3 di 7")).toBeInTheDocument();
    expect(within(gennaio).getByText("Concluso")).toBeInTheDocument();
    expect(within(gennaio).getByText("7 di 7")).toBeInTheDocument();
    expect(within(fermato).getByRole("link", { name: "Confronto interrotto" })).toHaveAttribute(
      "href",
      `/esperimenti/confronti/${ID_ESPERIMENTO_FERMATO}`,
    );
    expect(within(fermato).getByText("Fermato")).toBeInTheDocument();
    expect(within(fermato).getByText("2 di 7")).toBeInTheDocument();
  });

  it("UC-30: senza esperimenti l'elenco dice che non ce ne sono ancora", async () => {
    reteElenco();
    montaPagina();

    expect(await screen.findByText("Non ci sono ancora esperimenti.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("RNF-USA-06, UC-30: se l'elenco non si carica il messaggio è in un avviso con Riprova, che richiede di nuovo l'elenco", async () => {
    const rete = reteElenco({
      [URL_ELENCO]: [
        errore(500, "ERRORE_INTERNO", "Non riesco a leggere gli esperimenti. Riprova."),
        {
          stato: 200,
          corpo: [
            {
              id: ID_ESPERIMENTO_MARZO,
              nome: "Confronto di marzo",
              creato_il: "2026-12-20T12:00:00Z",
              stato: "IN_CORSO",
              configurazioni: 7,
              concluse: 0,
            },
          ],
        },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiModulo();

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent("Non riesco a leggere gli esperimenti. Riprova.");
    await utente.click(within(avviso).getByRole("button", { name: "Riprova" }));

    expect(await screen.findByRole("link", { name: "Confronto di marzo" })).toBeInTheDocument();
    expect(rete.di(URL_ELENCO)).toHaveLength(2);
  });
});

/** Dettaglio di un esperimento appena avviato: nessuna campagna ancora (forma di GET /{id}). */
function dettaglioProva(parziale: Record<string, unknown> = {}) {
  return {
    id: ID_ESPERIMENTO,
    nome: NOME_ESPERIMENTO,
    creato_il: "2026-12-25T10:00:00Z",
    stato: "IN_CORSO",
    motivo: null,
    categorie: CATEGORIE_IN_ORDINE,
    intensita: "STANDARD",
    ripetizioni: 3,
    seme: 42,
    campagne: [],
    tabella: [],
    ...parziale,
  };
}
