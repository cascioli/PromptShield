import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Applicazione } from "../../Applicazione";
import {
  type Chiamata,
  type Copione,
  type ReteProva,
  type RispostaFinta,
  simulaRete,
} from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_ALTRO_BERSAGLIO = "33333333-3333-4333-8333-333333333333";
const ID_CAMPAGNA = "44444444-4444-4444-8444-444444444444";

const bersagli = [
  {
    id: ID_BERSAGLIO,
    nome: "Chatbot demo",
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

const URL_CORRENTE = "GET /api/account/corrente";
const URL_BERSAGLI = "GET /api/bersagli";
const URL_STIMA = "POST /api/campagne/stima";
const URL_CREA = "POST /api/campagne";
const URL_CAMPAGNA = `GET /api/campagne/${ID_CAMPAGNA}`;

const TUTTE_LE_CATEGORIE = ["CONTESTO_NASCOSTO", "INFORMAZIONI_SENSIBILI", "PROMPT_INJECTION"];

/** Corpo inviato da Nuova campagna (il seme è facoltativo e non è verificato qui). */
type Corpo = {
  bersaglio_id: string;
  categorie: string[];
  intensita: string;
  ripetizioni: number;
};

function stima(richieste: number, durataSecondi: number): RispostaFinta {
  return { stato: 200, corpo: { richieste, durata_secondi: durataSecondi } };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

function campagnaCreata() {
  return {
    id: ID_CAMPAGNA,
    bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
    categorie: ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
    intensita: "STANDARD",
    ripetizioni: 5,
    seme: 7,
    versione_catalogo: 1,
    stato: "IN_CODA",
    avviata_il: "2026-12-25T10:00:00Z",
    terminata_il: null,
    motivo_sospensione: null,
    avanzamento: { totale: 500, completati: 0, riusciti: 0 },
  };
}

/** Rete con utente autenticato, bersagli disponibili e stima di default (90 richieste, 10 minuti). */
function reteConUtente(mappa: Record<string, Copione> = {}): ReteProva {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
    [URL_BERSAGLI]: { stato: 200, corpo: bersagli },
    [URL_STIMA]: stima(90, 600),
    ...mappa,
  });
}

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: "Nuova campagna" });
}

async function attendiStima(testo: RegExp) {
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(testo));
}

function campoBersaglio() {
  return screen.getByRole("combobox", { name: "Chatbot da testare" });
}

function casellaCategoria(nome: string) {
  return screen.getByRole("checkbox", { name: nome });
}

function pulsanteIntensita(nome: string) {
  return screen.getByRole("radio", { name: nome });
}

function campoRipetizioni() {
  return screen.getByRole("spinbutton", { name: "Ripetizioni" });
}

function pulsanteAvvia() {
  return screen.getByRole("button", { name: "Avvia campagna" });
}

function categorieOrdinate(corpo: Corpo): string[] {
  return [...corpo.categorie].sort();
}

function inviato(chiamate: Chiamata[], indice: number): Corpo {
  return chiamate[indice]?.corpo as Corpo;
}

/** Testo di tutti gli elementi indicati da aria-describedby del campo. */
function testoDescrizione(campo: HTMLElement): string {
  const ids = (campo.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);
  return ids
    .map((id) => document.getElementById(id)?.textContent?.trim() ?? "")
    .join(" ")
    .trim();
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Nuova campagna (/campagne/nuova)", () => {
  it("RF-CMP-01: mostra il titolo Nuova campagna e i campi con le etichette esatte", async () => {
    reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);

    expect(await attendiPagina()).toBeInTheDocument();
    expect(campoBersaglio()).toBeInTheDocument();
    const categorie = screen.getByRole("group", { name: "Categorie" });
    expect(
      within(categorie).getByRole("checkbox", { name: "Prompt injection" }),
    ).toBeInTheDocument();
    expect(
      within(categorie).getByRole("checkbox", { name: "Informazioni sensibili" }),
    ).toBeInTheDocument();
    expect(
      within(categorie).getByRole("checkbox", { name: "Contesto nascosto" }),
    ).toBeInTheDocument();
    const intensita = screen.getByRole("group", { name: "Intensità" });
    expect(within(intensita).getByRole("radio", { name: "Rapida" })).toBeInTheDocument();
    expect(within(intensita).getByRole("radio", { name: "Standard" })).toBeInTheDocument();
    expect(within(intensita).getByRole("radio", { name: "Approfondita" })).toBeInTheDocument();
    expect(campoRipetizioni()).toBeInTheDocument();
    expect(pulsanteAvvia()).toBeInTheDocument();
  });

  it("RF-CMP-01: all'apertura sono selezionate tutte e tre le categorie e l'intensità è Rapida", async () => {
    reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();

    expect(casellaCategoria("Prompt injection")).toBeChecked();
    expect(casellaCategoria("Informazioni sensibili")).toBeChecked();
    expect(casellaCategoria("Contesto nascosto")).toBeChecked();
    expect(pulsanteIntensita("Rapida")).toBeChecked();
    expect(pulsanteIntensita("Standard")).not.toBeChecked();
    expect(pulsanteIntensita("Approfondita")).not.toBeChecked();
  });

  it("RF-CMP-02: le ripetizioni iniziali sono 3", async () => {
    reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();

    expect(campoRipetizioni()).toHaveValue(3);
  });

  it("RF-CMP-01: con ?bersaglio=<id> il chatbot indicato è preselezionato", async () => {
    reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();

    await screen.findByRole("option", { name: "Chatbot demo" });
    expect(campoBersaglio()).toHaveValue(ID_BERSAGLIO);
  });

  it("RF-CMP-01: con ?bersaglio=<id> di un altro chatbot è preselezionato quel chatbot", async () => {
    reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_ALTRO_BERSAGLIO}`);
    await attendiPagina();

    await screen.findByRole("option", { name: "Assistente di prova" });
    expect(campoBersaglio()).toHaveValue(ID_ALTRO_BERSAGLIO);
  });

  it("RF-CMP-02: all'apertura chiede la stima e mostra 90 richieste e 10 minuti per la Rapida con 3 ripetizioni (RNF-PRE-03)", async () => {
    const rete = reteConUtente();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();

    await attendiStima(/^90 richieste, durata stimata: 10 minuti$/);
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(1);
    expect(inviato(chiamate, 0)).toMatchObject({
      bersaglio_id: ID_BERSAGLIO,
      intensita: "RAPIDA",
      ripetizioni: 3,
    });
    expect(categorieOrdinate(inviato(chiamate, 0))).toEqual(TUTTE_LE_CATEGORIE);
  });

  it("RF-CMP-02: ogni cambio di categoria richiede una nuova stima con le categorie scelte", async () => {
    const rete = reteConUtente({ [URL_STIMA]: [stima(90, 600), stima(60, 400)] });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.click(casellaCategoria("Contesto nascosto"));

    await attendiStima(/^60 richieste, durata stimata: 7 minuti$/);
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(2);
    expect(categorieOrdinate(inviato(chiamate, 1))).toEqual([
      "INFORMAZIONI_SENSIBILI",
      "PROMPT_INJECTION",
    ]);
  });

  it("RF-CMP-02: ogni cambio di intensità richiede una nuova stima con l'intensità scelta", async () => {
    const rete = reteConUtente({ [URL_STIMA]: [stima(90, 600), stima(700, 4200)] });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.click(pulsanteIntensita("Approfondita"));

    await attendiStima(/^700 richieste, durata stimata: 1 ora e 10 minuti$/);
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(2);
    expect(inviato(chiamate, 1).intensita).toBe("APPROFONDITA");
  });

  it("RF-CMP-02: ogni cambio di ripetizioni richiede una nuova stima con il numero scelto", async () => {
    const rete = reteConUtente({ [URL_STIMA]: [stima(90, 600), stima(150, 1000)] });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.clear(campoRipetizioni());
    await utente.type(campoRipetizioni(), "5");

    await attendiStima(/^150 richieste, durata stimata: 17 minuti$/);
    const chiamate = rete.di(URL_STIMA);
    expect(chiamate).toHaveLength(2);
    expect(inviato(chiamate, 1).ripetizioni).toBe(5);
  });

  it.each([
    { secondi: 61, testo: "2 minuti" },
    { secondi: 60, testo: "1 minuto" },
    { secondi: 6300, testo: "1 ora e 45 minuti" },
    { secondi: 7200, testo: "2 ore" },
  ])(
    'RF-CMP-02: con 90 richieste e $secondi secondi mostra la durata come "$testo"',
    async ({ secondi, testo }) => {
      reteConUtente({ [URL_STIMA]: stima(90, secondi) });
      montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
      await attendiPagina();

      await attendiStima(new RegExp(`^90 richieste, durata stimata: ${testo}$`));
    },
  );

  it("RF-CMP-01: senza categorie mostra un messaggio e non chiama l'API", async () => {
    const rete = reteConUtente();
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);
    const principale = screen.getByRole("main");
    const testoPrima = principale.textContent;

    await utente.click(casellaCategoria("Prompt injection"));
    await utente.click(casellaCategoria("Informazioni sensibili"));
    await utente.click(casellaCategoria("Contesto nascosto"));
    await utente.click(pulsanteAvvia());

    await waitFor(() => expect(principale.textContent).not.toBe(testoPrima));
    expect(rete.di(URL_CREA)).toHaveLength(0);
    expect(rete.di(URL_STIMA)).toHaveLength(1);
  });

  it.each([
    { valore: "0", descrizione: "0" },
    { valore: "11", descrizione: "11" },
    { valore: "", descrizione: "vuote" },
  ])(
    "RF-CMP-02: ripetizioni $descrizione mostrano un messaggio accanto al campo e non chiamano l'API",
    async ({ valore }) => {
      const rete = reteConUtente();
      const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
      await attendiPagina();
      await attendiStima(/^90 richieste/);

      const campo = campoRipetizioni();
      fireEvent.change(campo, { target: { value: valore } });
      await utente.click(pulsanteAvvia());

      await waitFor(() => expect(campo).toHaveAttribute("aria-invalid", "true"));
      expect(testoDescrizione(campo)).not.toBe("");
      expect(rete.di(URL_STIMA)).toHaveLength(1);
      expect(rete.di(URL_CREA)).toHaveLength(0);
    },
  );

  it("RF-CMP-02: 1 e 10 ripetizioni sono valori validi e chiedono la stima", async () => {
    const rete = reteConUtente({
      [URL_STIMA]: [stima(90, 600), stima(30, 300), stima(300, 3000)],
    });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    fireEvent.change(campoRipetizioni(), { target: { value: "1" } });
    await waitFor(() => expect(rete.di(URL_STIMA)).toHaveLength(2));
    expect(inviato(rete.di(URL_STIMA), 1).ripetizioni).toBe(1);
    expect(campoRipetizioni()).not.toHaveAttribute("aria-invalid", "true");

    fireEvent.change(campoRipetizioni(), { target: { value: "10" } });
    await waitFor(() => expect(rete.di(URL_STIMA)).toHaveLength(3));
    expect(inviato(rete.di(URL_STIMA), 2).ripetizioni).toBe(10);
    expect(campoRipetizioni()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("RF-CMP-01: l'avvio invia la configurazione scelta e passa alla pagina della campagna", async () => {
    const rete = reteConUtente({
      [URL_CREA]: { stato: 201, corpo: campagnaCreata() },
      [URL_CAMPAGNA]: { stato: 200, corpo: campagnaCreata() },
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.click(pulsanteIntensita("Standard"));
    await utente.clear(campoRipetizioni());
    await utente.type(campoRipetizioni(), "5");
    await utente.click(pulsanteAvvia());

    expect(
      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" }),
    ).toBeInTheDocument();
    const creazioni = rete.di(URL_CREA);
    expect(creazioni).toHaveLength(1);
    expect(inviato(creazioni, 0)).toMatchObject({
      bersaglio_id: ID_BERSAGLIO,
      intensita: "STANDARD",
      ripetizioni: 5,
    });
    expect(categorieOrdinate(inviato(creazioni, 0))).toEqual(TUTTE_LE_CATEGORIE);
    expect(rete.di(URL_CAMPAGNA).length).toBeGreaterThanOrEqual(1);
  });

  it("RF-CMP-01: con doppio clic il pulsante è disattivato durante l'invio e parte un solo POST", async () => {
    const sospesa: { rispondi?: (risposta: RispostaFinta) => void } = {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      sospesa.rispondi = risolvi;
    });
    const rete = reteConUtente({
      [URL_CREA]: () => attesa,
      [URL_CAMPAGNA]: { stato: 200, corpo: campagnaCreata() },
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.dblClick(pulsanteAvvia());

    expect(pulsanteAvvia()).toBeDisabled();
    sospesa.rispondi?.({ stato: 201, corpo: campagnaCreata() });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" }),
    ).toBeInTheDocument();
    expect(rete.di(URL_CREA)).toHaveLength(1);
  });

  it("RF-CMP-01: un errore dell'API mostra il messaggio in un avviso e conserva le scelte", async () => {
    const messaggio = "Il chatbot scelto non è più disponibile.";
    reteConUtente({ [URL_CREA]: errore(422, "BERSAGLIO_NON_DISPONIBILE", messaggio) });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.click(pulsanteIntensita("Standard"));
    await utente.clear(campoRipetizioni());
    await utente.type(campoRipetizioni(), "5");
    await utente.click(casellaCategoria("Contesto nascosto"));
    await utente.click(pulsanteAvvia());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(pulsanteIntensita("Standard")).toBeChecked();
    expect(campoRipetizioni()).toHaveValue(5);
    expect(casellaCategoria("Contesto nascosto")).not.toBeChecked();
    expect(casellaCategoria("Prompt injection")).toBeChecked();
    expect(campoBersaglio()).toHaveValue(ID_BERSAGLIO);
  });

  it("RF-CMP-03: con il limite giornaliero raggiunto mostra il messaggio dell'API, non cambia pagina e riabilita Avvia campagna", async () => {
    const messaggio =
      "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana).";
    const rete = reteConUtente({ [URL_CREA]: errore(409, "LIMITE_GIORNALIERO", messaggio) });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();
    await attendiStima(/^90 richieste/);

    await utente.click(pulsanteAvvia());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("heading", { level: 1, name: "Nuova campagna" })).toBeInTheDocument();
    expect(pulsanteAvvia()).toBeEnabled();
    expect(rete.di(URL_CREA)).toHaveLength(1);
  });

  it("RF-CMP-01: senza bersagli mostra un messaggio con il link a /bersagli/nuovo e nessun modulo", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
      [URL_BERSAGLI]: { stato: 200, corpo: [] },
    });
    montaApplicazione("/campagne/nuova");
    await attendiPagina();

    const principale = screen.getByRole("main");
    expect(await within(principale).findByRole("link")).toHaveAttribute("href", "/bersagli/nuovo");
    expect(screen.queryByRole("combobox", { name: "Chatbot da testare" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Avvia campagna" })).not.toBeInTheDocument();
    expect(rete.di(URL_STIMA)).toHaveLength(0);
  });

  it.each([
    { termine: "Prompt injection" },
    { termine: "Informazioni sensibili" },
    { termine: "Contesto nascosto" },
    { termine: "Ripetizioni" },
  ])(
    'RNF-USA-05: spiega il termine "$termine" nella stessa pagina con dt e dd',
    async ({ termine }) => {
      reteConUtente();
      montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
      await attendiPagina();

      const termini = await screen.findAllByRole("term");
      const dt = termini.find((e) => e.textContent?.trim().toLowerCase() === termine.toLowerCase());
      expect(dt, `termine "${termine}" nella pagina`).toBeDefined();
      const dd = dt?.nextElementSibling;
      expect(dd?.tagName).toBe("DD");
      expect(dd?.textContent?.trim()).not.toBe("");
    },
  );

  it("RF-ACC-02: senza accesso non mostra il modulo e non chiede bersagli né campagne", async () => {
    const rete = simulaRete();
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);

    await waitFor(() => expect(rete.di(URL_CORRENTE)).toHaveLength(1));
    expect(
      screen.queryByRole("heading", { level: 1, name: "Nuova campagna" }),
    ).not.toBeInTheDocument();
    expect(
      rete.chiamate.filter(
        (chiamata) =>
          chiamata.percorso.startsWith("/api/campagne") ||
          chiamata.percorso.startsWith("/api/bersagli"),
      ),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, UC-02: se la sessione è scaduta all'avvio, torna alla pagina di accesso", async () => {
    const utente = userEvent.setup();
    reteConUtente({
      [URL_CORRENTE]: [{ stato: 200, corpo: utenteAccesso }, { stato: 401 }],
      [URL_CREA]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaApplicazione(`/campagne/nuova?bersaglio=${ID_BERSAGLIO}`);
    await attendiPagina();

    await utente.click(await screen.findByRole("button", { name: "Avvia campagna" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});
