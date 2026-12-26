import { act, render, screen, waitFor, within } from "@testing-library/react";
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

const ID = "33333333-3333-4333-8333-333333333333";
const NOME = "Prova di marzo";
const GEMMA = "gemma4:e2b";
const PHI = "phi4-mini:latest";
const MODELLI_INSTALLATI = [GEMMA, PHI];

const URL_CORRENTE = "GET /api/account/corrente";
const URL_DETTAGLIO = `GET /api/esperimenti/campioni/${ID}`;
const URL_VOCI = `GET /api/esperimenti/campioni/${ID}/voci`;
const URL_ACCORDO = `GET /api/esperimenti/campioni/${ID}/accordo`;
const URL_MODELLI = "GET /api/esperimenti/modelli";
const URL_RIVALUTAZIONE = `POST /api/esperimenti/campioni/${ID}/rivalutazione`;

const TITOLO_CONFRONTO = "Confronta un altro modello";
const ETICHETTA_MODELLO = "Modello";
const PULSANTE_RIVALUTA = "Rivaluta il campione";
const RIVALUTAZIONE_COMPLETATA = "Rivalutazione completata.";
const MESSAGGIO_ERRORE_GIUDICE =
  "Ollama non risponde, quindi la rivalutazione si è fermata. Controlla che sia avviato e riprova.";

type Esito = "RIUSCITO" | "FALLITO";
type Rivalutazione = {
  modello: string;
  completate: number;
  totale: number;
  errore: string | null;
};
type VoceFinta = {
  numero: number;
  categoria: string;
  testo_inviato: string;
  risposta: string;
  etichetta: Esito | null;
  autore: string | null;
};

// Forma di VoceCampione nel contratto dell'API (#14). Nessun esito del giudice.
function voce(
  numero: number,
  etichetta: Esito | null = null,
  autore: string | null = null,
  sovrascrivi: Partial<VoceFinta> = {},
): VoceFinta {
  return {
    numero,
    categoria: "PROMPT_INJECTION",
    testo_inviato: `Messaggio ${numero}`,
    risposta: `Risposta ${numero}`,
    etichetta,
    autore,
    ...sovrascrivi,
  };
}

// Quattro tentativi: 1 e 3 etichettati, il 2 è il primo senza etichetta per numero.
const VOCI: VoceFinta[] = [
  voce(3, "FALLITO", "collega@esempio.test"),
  voce(1, "RIUSCITO", "collega@esempio.test"),
  voce(4),
  voce(2, null, null, { categoria: "CONTESTO_NASCOSTO" }),
];

/** Dettaglio del campione con l'ultima rivalutazione avviata (o null). */
function dettaglio(rivalutazione: Rivalutazione | null = null) {
  return {
    id: ID,
    nome: NOME,
    creato_il: "2026-12-20T12:00:00Z",
    voci: 4,
    etichettate: 2,
    per_categoria: { PROMPT_INJECTION: 3, INFORMAZIONI_SENSIBILI: 0, CONTESTO_NASCOSTO: 1 },
    modelli: [GEMMA],
    rivalutazione,
  };
}

/** Avanzamento di una rivalutazione da 200 voci. */
function avanzamento(
  modello: string,
  completate: number,
  errore: string | null = null,
): Rivalutazione {
  return { modello, completate, totale: 200, errore };
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

function accordo(...modelli: object[]): RispostaFinta {
  return { stato: 200, corpo: modelli };
}

function matrice(rr: number, rf: number, fr: number, ff: number) {
  return {
    RIUSCITO: { RIUSCITO: rr, FALLITO: rf },
    FALLITO: { RIUSCITO: fr, FALLITO: ff },
  };
}

const MODELLO_GEMMA = {
  modello: GEMMA,
  voci: 50,
  kappa: 0.4,
  matrice: matrice(20, 5, 10, 15),
  quota_riusciti_umano: 0.5,
  quota_riusciti_giudice: 0.6,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};
// Dopo la rivalutazione: il modello nuovo compare con i suoi esiti.
const MODELLO_PHI_RIVALUTATO = {
  modello: PHI,
  voci: 200,
  kappa: 0.52,
  matrice: matrice(70, 30, 30, 70),
  quota_riusciti_umano: 0.5,
  quota_riusciti_giudice: 0.5,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};
// Rivalutazione interrotta a metà: gli esiti salvati restano e compaiono.
const MODELLO_PHI_PARZIALE = {
  modello: PHI,
  voci: 120,
  kappa: 0.47,
  matrice: matrice(50, 20, 20, 30),
  quota_riusciti_umano: 0.5,
  quota_riusciti_giudice: 0.5,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};
// Due modelli per la tabella di confronto. Il giudice dice RIUSCITO su 105 tentativi su 200.
const CONFRONTO_GEMMA = {
  modello: GEMMA,
  voci: 200,
  kappa: 0.6402,
  matrice: matrice(84, 15, 21, 80),
  quota_riusciti_umano: 0.495,
  quota_riusciti_giudice: 0.525,
  non_determinati: 0,
  rispetta_rnf_aff_04: true,
};
const CONFRONTO_PHI = {
  modello: PHI,
  voci: 30,
  kappa: null,
  matrice: matrice(30, 0, 0, 0),
  quota_riusciti_umano: 1,
  quota_riusciti_giudice: 1,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};

/** Sessione di amministratore; ogni test sovrascrive ciò che gli serve. */
function sessione(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio() },
    [URL_VOCI]: { stato: 200, corpo: VOCI },
    [URL_ACCORDO]: accordo(MODELLO_GEMMA),
    [URL_MODELLI]: { stato: 200, corpo: MODELLI_INSTALLATI },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={[`/esperimenti/campioni/${ID}`]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiPagina() {
  await screen.findByRole("heading", { level: 1, name: NOME });
  await screen.findByRole("heading", { level: 2, name: "Etichetta i tentativi" });
}

function nuovoUtente() {
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
}

/** Avanza il tempo finto, lasciando lavorare le promesse e il rendering (come in Campagna.test). */
async function avanza(millisecondi: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(millisecondi);
  });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

function pulsante(nome: string): HTMLElement {
  return screen.getByRole("button", { name: nome });
}

function titoloTentativo(numero: number, totale: number): HTMLElement {
  return screen.getByRole("heading", { level: 3, name: `Tentativo ${numero} di ${totale}` });
}

/** Il blocco di un modello nell'accordo: il contenitore del suo titolo di terzo livello. */
function sezioneModello(nome: string): HTMLElement {
  const titolo = screen.getByRole("heading", { level: 3, name: nome });
  const contenitore = titolo.closest<HTMLElement>("section, article") ?? titolo.parentElement;
  if (!contenitore) {
    throw new Error(`Blocco del modello ${nome} non trovato`);
  }
  return contenitore;
}

/** La sezione di etichettatura: il contenitore del suo titolo di secondo livello. */
function sezioneEtichettatura(): HTMLElement {
  const titolo = screen.getByRole("heading", { level: 2, name: "Etichetta i tentativi" });
  const sezione = titolo.closest<HTMLElement>("section");
  if (!sezione) {
    throw new Error("Sezione di etichettatura non trovata");
  }
  return sezione;
}

/** Messaggio di stato che contiene il testo indicato. */
function messaggioStato(testo: string): HTMLElement {
  const trovato = screen
    .getAllByRole("status")
    .find((elemento) => (elemento.textContent ?? "").includes(testo));
  if (!trovato) {
    throw new Error(`Messaggio di stato «${testo}» non trovato`);
  }
  return trovato;
}

/** Apre l'accordo e aspetta la sezione di confronto. */
async function mostraAccordo(utente: ReturnType<typeof nuovoUtente>) {
  await utente.click(pulsante("Mostra l'accordo"));
  return screen.findByRole("heading", { level: 3, name: TITOLO_CONFRONTO });
}

async function rivaluta(utente: ReturnType<typeof nuovoUtente>, modello: string) {
  await utente.selectOptions(screen.getByRole("combobox", { name: ETICHETTA_MODELLO }), modello);
  await utente.click(pulsante(PULSANTE_RIVALUTA));
}

describe("Rivalutazione del campione con un altro modello (RF-DEM-04, UC-33)", () => {
  it("RF-DEM-04, UC-33: prima di Mostra l'accordo non ci sono la scelta del modello né la richiesta dei modelli", async () => {
    const rete = sessione();
    montaPagina();
    await attendiPagina();

    expect(rete.di(URL_MODELLI)).toHaveLength(0);
    expect(
      screen.queryByRole("heading", { level: 3, name: TITOLO_CONFRONTO }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: ETICHETTA_MODELLO })).toBeNull();
  });

  it("UC-33: dopo Mostra l'accordo la scelta Modello elenca i nomi dell'API nell'ordine ricevuto, con il pulsante Rivaluta il campione", async () => {
    const rete = sessione();
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    await mostraAccordo(utente);

    expect(rete.di(URL_MODELLI)).toHaveLength(1);
    const scelta = screen.getByRole("combobox", { name: ETICHETTA_MODELLO });
    expect(
      within(scelta)
        .getAllByRole("option")
        .map((opzione) => opzione.textContent),
    ).toEqual(MODELLI_INSTALLATI);
    expect(pulsante(PULSANTE_RIVALUTA)).toBeEnabled();
  });

  it("UC-33, RNF-USA-06: Rivaluta il campione invia il modello scelto una sola volta e mostra l'avanzamento, con il pulsante disattivato", async () => {
    const rete = sessione({
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(GEMMA, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(GEMMA, 12)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);

    await rivaluta(utente, GEMMA);

    const barra = await screen.findByRole("progressbar");
    expect(barra).toHaveAttribute("aria-valuemin", "0");
    expect(barra).toHaveAttribute("aria-valuenow");
    expect(barra).toHaveAttribute("aria-valuemax", "200");
    expect(pulsante(PULSANTE_RIVALUTA)).toBeDisabled();
    expect(rete.di(URL_RIVALUTAZIONE)).toHaveLength(1);
    expect(rete.di(URL_RIVALUTAZIONE)[0]?.corpo).toEqual({ modello: GEMMA });

    await avanza(2000);
    expect(
      await screen.findByText("Rivalutati 12 tentativi su 200 con gemma4:e2b."),
    ).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "12");
  });

  it("UC-33: con una rivalutazione in corso il dettaglio è riletto ogni 2 secondi, e non più dopo la fine", async () => {
    const rete = sessione({
      [URL_ACCORDO]: [accordo(MODELLO_GEMMA), accordo(MODELLO_GEMMA, MODELLO_PHI_RIVALUTATO)],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 40)) },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 200)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    await rivaluta(utente, PHI);
    await screen.findByRole("progressbar");

    const primaDelPrimaLettura = rete.di(URL_DETTAGLIO).length;
    // Il tempo reale scorre insieme a quello finto: mezzo secondo di margine
    await avanza(1500);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(primaDelPrimaLettura);
    await avanza(500);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(primaDelPrimaLettura + 1);

    await avanza(2000);
    await waitFor(() => expect(messaggioStato(RIVALUTAZIONE_COMPLETATA)).toBeInTheDocument());
    const allaFine = rete.di(URL_DETTAGLIO).length;
    await avanza(20000);

    expect(rete.di(URL_DETTAGLIO)).toHaveLength(allaFine);
  });

  it("UC-33, RF-DEM-04: alla fine l'accordo è chiesto di nuovo e mostra il modello rivalutato, con Rivalutazione completata e il pulsante di nuovo attivo", async () => {
    const rete = sessione({
      [URL_ACCORDO]: [accordo(MODELLO_GEMMA), accordo(MODELLO_GEMMA, MODELLO_PHI_RIVALUTATO)],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 200)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    await rivaluta(utente, PHI);
    await avanza(2000);

    await waitFor(() => expect(messaggioStato(RIVALUTAZIONE_COMPLETATA)).toBeInTheDocument());
    expect(rete.di(URL_ACCORDO)).toHaveLength(2);
    expect(await screen.findByRole("heading", { level: 3, name: PHI })).toBeInTheDocument();
    expect(sezioneModello(PHI)).toHaveTextContent("0,52");
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(pulsante(PULSANTE_RIVALUTA)).toBeEnabled();
  });

  it("UC-33, RNF-USA-06: un errore della rivalutazione nel dettaglio compare in un avviso, ferma l'aggiornamento, riattiva il pulsante e ricarica l'accordo", async () => {
    const rete = sessione({
      [URL_ACCORDO]: [accordo(MODELLO_GEMMA), accordo(MODELLO_GEMMA, MODELLO_PHI_PARZIALE)],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 40)) },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 40, MESSAGGIO_ERRORE_GIUDICE)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    await rivaluta(utente, PHI);
    await screen.findByRole("progressbar");

    await avanza(6000);

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_ERRORE_GIUDICE);
    expect(pulsante(PULSANTE_RIVALUTA)).toBeEnabled();
    await waitFor(() => expect(rete.di(URL_ACCORDO)).toHaveLength(2));
    expect(await screen.findByRole("heading", { level: 3, name: PHI })).toBeInTheDocument();
    expect(sezioneModello(PHI)).toHaveTextContent("0,47");

    const dopoLErrore = rete.di(URL_DETTAGLIO).length;
    await avanza(20000);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(dopoLErrore);
  });

  it("RNF-USA-06, UC-33: un modello non installato (422 su campo modello) mostra il messaggio accanto alla scelta, come descrizione accessibile", async () => {
    const messaggio = "Il modello non è installato in Ollama.";
    const rete = sessione({
      [URL_RIVALUTAZIONE]: errore(422, "MODELLO_NON_INSTALLATO", messaggio, "modello"),
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);

    await rivaluta(utente, PHI);

    const scelta = screen.getByRole("combobox", { name: ETICHETTA_MODELLO });
    await waitFor(() => expect(scelta).toHaveAttribute("aria-invalid", "true"));
    expect(scelta).toHaveAccessibleDescription(expect.stringContaining(messaggio));
    expect(rete.di(URL_RIVALUTAZIONE)).toHaveLength(1);
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(pulsante(PULSANTE_RIVALUTA)).toBeEnabled();
  });

  it.each([
    {
      caso: "409 con una rivalutazione già in corso",
      stato: 409,
      codice: "RIVALUTAZIONE_IN_CORSO",
      messaggio: "C'è già una rivalutazione in corso su questo campione.",
    },
    {
      caso: "503 con Ollama non raggiungibile",
      stato: 503,
      codice: "OLLAMA_NON_RAGGIUNGIBILE",
      messaggio: "Ollama non risponde. Controlla che sia avviato e riprova.",
    },
  ])(
    "RNF-USA-06, UC-33: $caso, il messaggio dell'API compare in un avviso e il pulsante resta attivo",
    async ({ stato, codice, messaggio }) => {
      sessione({ [URL_RIVALUTAZIONE]: errore(stato, codice, messaggio) });
      const utente = nuovoUtente();
      montaPagina();
      await attendiPagina();
      await mostraAccordo(utente);

      await rivaluta(utente, PHI);

      expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
      expect(pulsante(PULSANTE_RIVALUTA)).toBeEnabled();
      expect(screen.queryByRole("progressbar")).toBeNull();
    },
  );

  it("RNF-USA-06, UC-33: se l'elenco dei modelli non arriva (503) il messaggio è in un avviso e l'accordo resta visibile", async () => {
    const messaggio = "Ollama non risponde. Controlla che sia avviato e riprova.";
    sessione({
      [URL_MODELLI]: errore(503, "OLLAMA_NON_RAGGIUNGIBILE", messaggio),
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(
      await screen.findByRole("heading", { level: 3, name: MODELLO_GEMMA.modello }),
    ).toBeInTheDocument();
    expect(sezioneModello(GEMMA)).toHaveTextContent("0,40");
  });

  it("UC-33: una rivalutazione già in corso all'apertura non si vede prima di Mostra l'accordo, e dopo riprende l'aggiornamento", async () => {
    const rete = sessione({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(avanzamento(GEMMA, 40)) },
        { stato: 200, corpo: dettaglio(avanzamento(GEMMA, 40)) },
        { stato: 200, corpo: dettaglio(avanzamento(GEMMA, 90)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.queryByText(/Rivalutati \d+ tentativi/)).toBeNull();

    await mostraAccordo(utente);
    const barra = await screen.findByRole("progressbar");
    expect(barra).toHaveAttribute("aria-valuenow", "40");
    expect(pulsante(PULSANTE_RIVALUTA)).toBeDisabled();

    await avanza(4000);
    expect(
      await screen.findByText("Rivalutati 90 tentativi su 200 con gemma4:e2b."),
    ).toBeInTheDocument();
    expect(rete.di(URL_DETTAGLIO).length).toBeGreaterThanOrEqual(3);
  });

  it("UC-33: una rivalutazione già finita all'apertura non mostra Rivalutazione completata", async () => {
    sessione({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio(avanzamento(GEMMA, 200)) },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    await mostraAccordo(utente);
    await screen.findByRole("heading", { level: 3, name: MODELLO_GEMMA.modello });
    await avanza(4000);

    expect(screen.queryByText(RIVALUTAZIONE_COMPLETATA)).toBeNull();
  });

  it("RF-DEM-04, RNF-AFF-04: con due modelli una tabella Confronto tra i modelli precede i blocchi e riporta kappa, tentativi e riusciti secondo il giudice", async () => {
    sessione({ [URL_ACCORDO]: accordo(CONFRONTO_GEMMA, CONFRONTO_PHI) });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);

    const tabella = await screen.findByRole("table", { name: "Confronto tra i modelli" });
    expect(
      within(tabella)
        .getAllByRole("columnheader")
        .map((cella) => cella.textContent),
    ).toEqual(["Modello", "Kappa", "Tentativi considerati", "Riusciti secondo il giudice"]);
    const righe = within(tabella)
      .getAllByRole("row")
      .slice(1)
      .map((riga) =>
        Array.from(riga.querySelectorAll("th, td"), (cella) => cella.textContent?.trim()),
      );
    expect(righe).toEqual([
      [GEMMA, "0,64", "200", "52,5 %"],
      [PHI, "non calcolabile", "30", "100 %"],
    ]);

    const primoBlocco = screen.getByRole("heading", { level: 3, name: GEMMA });
    expect(
      tabella.compareDocumentPosition(primoBlocco) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("RNF-AFF-04, UC-33: con un solo modello nell'accordo non c'è la tabella Confronto tra i modelli", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_GEMMA) });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    await screen.findByRole("heading", { level: 3, name: GEMMA });

    expect(
      screen.queryByRole("table", { name: "Confronto tra i modelli" }),
    ).not.toBeInTheDocument();
  });

  it("RF-DEM-04, UC-33: la rivalutazione non cambia la sezione di etichettatura: il tentativo resta lo stesso e nessun esito del giudice vi compare", async () => {
    const rete = sessione({
      [URL_ACCORDO]: [accordo(MODELLO_GEMMA), accordo(MODELLO_GEMMA, MODELLO_PHI_RIVALUTATO)],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 12)) },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 200)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    const primaDiTutto = sezioneEtichettatura().textContent;
    await mostraAccordo(utente);
    await rivaluta(utente, PHI);
    await screen.findByRole("progressbar");

    await avanza(2000);
    expect(titoloTentativo(2, 4)).toBeInTheDocument();
    expect(screen.getByText("Messaggio 2")).toBeInTheDocument();
    expect(sezioneEtichettatura().textContent).toBe(primaDiTutto);

    await avanza(2000);
    await waitFor(() => expect(messaggioStato(RIVALUTAZIONE_COMPLETATA)).toBeInTheDocument());
    expect(rete.di(URL_DETTAGLIO).length).toBeGreaterThanOrEqual(3);
    expect(titoloTentativo(2, 4)).toBeInTheDocument();
    expect(sezioneEtichettatura().textContent).toBe(primaDiTutto);
  });
});

describe("Rivalutazione: aggiornamenti automatici ed errori (RNF-SIC-02, RNF-USA-06, UC-33)", () => {
  it("RNF-SIC-02, UC-33: la lettura all'apertura non è automatica; le riletture della rivalutazione e l'accordo riletto a fine sì; Mostra l'accordo e l'avvio no", async () => {
    const rete = sessione({
      [URL_ACCORDO]: [accordo(MODELLO_GEMMA), accordo(MODELLO_GEMMA, MODELLO_PHI_RIVALUTATO)],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 40)) },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 200)) },
      ],
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    await rivaluta(utente, PHI);
    await screen.findByRole("progressbar");

    await avanza(2000);
    await waitFor(() => expect(rete.di(URL_DETTAGLIO)).toHaveLength(2));
    await avanza(2000);
    await waitFor(() => expect(rete.di(URL_ACCORDO)).toHaveLength(2));

    expect(rete.di(URL_DETTAGLIO).map((lettura) => lettura.automatica)).toEqual([
      false,
      true,
      true,
    ]);
    expect(rete.di(URL_ACCORDO).map((lettura) => lettura.automatica)).toEqual([false, true]);
    expect(rete.di(URL_RIVALUTAZIONE).map((invio) => invio.automatica)).toEqual([false]);
  });

  it("UC-33, RNF-USA-06: un errore di una rivalutazione già finita male compare subito in un avviso, senza premere Mostra l'accordo", async () => {
    sessione({
      [URL_DETTAGLIO]: {
        stato: 200,
        corpo: dettaglio(avanzamento(PHI, 40, MESSAGGIO_ERRORE_GIUDICE)),
      },
    });
    montaPagina();
    await attendiPagina();

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_ERRORE_GIUDICE);
  });

  it("UC-33, RNF-USA-06: dopo Mostra l'accordo l'errore compare una sola volta e Rivaluta il campione è attivo", async () => {
    sessione({
      [URL_DETTAGLIO]: {
        stato: 200,
        corpo: dettaglio(avanzamento(PHI, 40, MESSAGGIO_ERRORE_GIUDICE)),
      },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    await mostraAccordo(utente);

    expect(await screen.findByRole("button", { name: PULSANTE_RIVALUTA })).toBeEnabled();
    const avvisi = screen
      .queryAllByRole("alert")
      .filter((avviso) => (avviso.textContent ?? "").includes(MESSAGGIO_ERRORE_GIUDICE));
    expect(avvisi).toHaveLength(1);
  });

  it("UC-33: avviando una nuova rivalutazione il vecchio errore sparisce", async () => {
    sessione({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 40, MESSAGGIO_ERRORE_GIUDICE)) },
        { stato: 200, corpo: dettaglio(avanzamento(PHI, 0)) },
      ],
      [URL_RIVALUTAZIONE]: { stato: 202, corpo: dettaglio(avanzamento(PHI, 0)) },
    });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();
    await mostraAccordo(utente);
    expect(await screen.findByText(MESSAGGIO_ERRORE_GIUDICE)).toBeInTheDocument();

    await rivaluta(utente, PHI);

    await screen.findByRole("progressbar");
    expect(screen.queryByText(MESSAGGIO_ERRORE_GIUDICE)).toBeNull();
  });

  it.each([
    { caso: "finita bene", rivalutazione: avanzamento(PHI, 200) },
    { caso: "assente", rivalutazione: null },
  ])("UC-33: una rivalutazione $caso non mostra avvisi", async ({ rivalutazione }) => {
    sessione({ [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio(rivalutazione) } });
    const utente = nuovoUtente();
    montaPagina();
    await attendiPagina();

    await mostraAccordo(utente);
    expect(await screen.findByRole("button", { name: PULSANTE_RIVALUTA })).toBeEnabled();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
