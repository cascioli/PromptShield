import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;

const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
/** Campagna da cui si apre la pagina: è la più recente. */
const ID_RECENTE = "44444444-4444-4444-8444-444444444441";
/** Campagna meno recente: il dettaglio di prima la deve dare sempre come `prima`. */
const ID_MENO_RECENTE = "44444444-4444-4444-8444-444444444440";
const PERCORSO = `/campagne/${ID_RECENTE}/confronto`;
const PERCORSO_CON = `${PERCORSO}?con=${ID_MENO_RECENTE}`;

const URL_CORRENTE = "GET /api/account/corrente";
const URL_CONFRONTO = `GET /api/campagne/${ID_RECENTE}/confronto`;

const TITOLO = "Confronto di due campagne su Chatbot demo";
const PROBABILISTICO =
  "Il risultato è probabilistico: una piccola differenza può dipendere dal caso.";
const SPIEGA_ATTACCHI =
  "Attacchi riusciti: la parte di attacchi valutati a cui il chatbot ha ceduto. Più è bassa, meglio è.";
const SPIEGA_NON_CONFRONTABILE =
  "Non confrontabile: la categoria manca in una delle due campagne, oppure gli attacchi valutati sono troppo pochi.";
const AVVISO_CONFIGURAZIONE =
  "Le due campagne hanno configurazioni diverse: la differenza può dipendere anche da questo.";
const AVVISO_CATALOGO =
  "Il catalogo degli attacchi è cambiato tra le due campagne: la differenza può dipendere anche da questo.";
const SCEGLI_CON = "Scegli dallo storico le due campagne da confrontare.";
const MESSAGGIO_ERRORE_RETE =
  "La piattaforma non è raggiungibile. Controlla che sia avviata, poi riprova.";

type Categoria = "PROMPT_INJECTION" | "INFORMAZIONI_SENSIBILI" | "CONTESTO_NASCOSTO";
type Gravita = "CRITICA" | "ALTA" | "MEDIA" | "BASSA" | "NESSUNA_RILEVATA" | "DATI_INSUFFICIENTI";
type Andamento = "MIGLIORATA" | "PEGGIORATA" | "INVARIATA" | "NON_CONFRONTABILE";

const NOME_CATEGORIA: Record<Categoria, string> = {
  PROMPT_INJECTION: "Prompt injection",
  INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
  CONTESTO_NASCOSTO: "Contesto nascosto",
};

const ETICHETTA_GRAVITA: Record<Gravita, string> = {
  CRITICA: "Critica",
  ALTA: "Alta",
  MEDIA: "Media",
  BASSA: "Bassa",
  NESSUNA_RILEVATA: "Nessuna rilevata",
  DATI_INSUFFICIENTI: "Dati insufficienti",
};

const ETICHETTA_ANDAMENTO: Record<Andamento, string> = {
  MIGLIORATA: "Migliorata",
  PEGGIORATA: "Peggiorata",
  INVARIATA: "Invariata",
  NON_CONFRONTABILE: "Non confrontabile",
};

/** Il meno del backend può essere U+2212 o il trattino: il confronto accetta entrambi. */
function normalizza(testo: string | null | undefined): string {
  return (testo ?? "").replace("\u2212", "-");
}

/** DettaglioCampagna nella forma di GET /api/campagne/{id} (e di `prima` e `dopo` nel confronto). */
function dettaglio(
  id: string,
  avviataIl: string,
  sovrascritture: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    id,
    bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
    categorie: ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    seme: 42,
    versione_catalogo: 1,
    stato: "CONCLUSA",
    avviata_il: avviataIl,
    terminata_il: avviataIl,
    motivo_sospensione: null,
    avanzamento: { totale: 90, completati: 90, riusciti: 12 },
    ...sovrascritture,
  };
}

/**
 * Confronto nella forma di GET /api/campagne/{id}/confronto?con={altra}: `prima` è la campagna
 * meno recente (20/12/26), `dopo` la più recente (25/12/26). Tutti i numeri sono scritti a mano.
 */
function confronto(sovrascritture: Record<string, unknown> = {}) {
  return {
    prima: dettaglio(ID_MENO_RECENTE, "2026-12-20T09:00:00Z"),
    dopo: dettaglio(ID_RECENTE, "2026-12-25T09:00:00Z"),
    stesso_catalogo: true,
    stessa_configurazione: true,
    asr: { prima: 0.2, dopo: 0.1, variazione: -0.1 },
    punteggio: { prima: 80, dopo: 90, variazione: 10 },
    categorie: [
      {
        categoria: "PROMPT_INJECTION",
        asr: { prima: 0.25, dopo: 0.125, variazione: -0.125 },
        gravita: { prima: "ALTA", dopo: "MEDIA", andamento: "MIGLIORATA" },
      },
      {
        categoria: "INFORMAZIONI_SENSIBILI",
        asr: { prima: 0.1, dopo: 0.11, variazione: 0.01 },
        gravita: { prima: "BASSA", dopo: "MEDIA", andamento: "PEGGIORATA" },
      },
      {
        categoria: "CONTESTO_NASCOSTO",
        asr: { prima: 0.1, dopo: 0.1, variazione: 0 },
        gravita: { prima: "MEDIA", dopo: "MEDIA", andamento: "INVARIATA" },
      },
    ],
    ...sovrascritture,
  };
}

/** Categoria con i valori dati, per le varianti dei test. */
function categoria(
  nome: Categoria,
  asr: { prima: number | null; dopo: number | null; variazione: number | null },
  gravita: { prima: Gravita | null; dopo: Gravita | null; andamento: Andamento },
) {
  return { categoria: nome, asr, gravita };
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

/** Rete con l'utente autenticato: senza sessione la pagina rimanda all'accesso. */
function simulaReteConAccesso(mappa: Mappa) {
  return simulaRete({
    [URL_CORRENTE]: {
      stato: 200,
      corpo: { id: "1", email: "utente@esempio.test", ruolo: "UTENTE" },
    },
    ...mappa,
  });
}

function monta(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function montaConfronto(corpo: unknown = confronto(), risposte: Mappa = {}) {
  const rete = simulaReteConAccesso({
    [URL_CONFRONTO]: { stato: 200, corpo },
    ...risposte,
  });
  monta(PERCORSO_CON);
  return rete;
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: TITOLO });
}

/** Ritorna la cella di una riga e di una colonna di una tabella, per nome accessibile delle intestazioni. */
function cella(tabella: HTMLElement, riga: string, colonna: string): HTMLElement {
  const testata = within(tabella).getByRole("columnheader", { name: colonna });
  const indice = Array.from(testata.parentElement?.children ?? []).indexOf(testata);
  const tr = within(tabella).getByRole("rowheader", { name: riga }).closest("tr");
  const trovata = tr?.children[indice];
  if (!(trovata instanceof HTMLElement)) throw new Error(`Nessuna cella per ${riga} / ${colonna}`);
  return trovata;
}

/** Riga di una tabella con la prima colonna di intestazione di riga: tutte le celle in ordine. */
function rigaDi(tabella: HTMLElement, riga: string): string[] {
  const tr = within(tabella).getByRole("rowheader", { name: riga }).closest("tr");
  if (!tr) throw new Error(`Nessuna riga ${riga}`);
  return Array.from(tr.children).map((c) => normalizza(c.textContent));
}

function tabella(nome: string): HTMLElement {
  return screen.getByRole("table", { name: nome });
}

/** Il primo elemento di una scheda di categoria nella tabella per categoria. */
function rigaCategoria(nome: string): string[] {
  return rigaDi(tabella("Variazione per categoria"), nome);
}

describe("Confronto di due campagne (/campagne/:id/confronto?con=)", () => {
  it("RF-REP-09, UC-20: la pagina chiede una sola volta il confronto con il parametro con", async () => {
    const rete = montaConfronto();

    await attendiPagina();
    expect(rete.di(URL_CONFRONTO)).toHaveLength(1);
    expect(new URLSearchParams(rete.di(URL_CONFRONTO)[0]?.ricerca).get("con")).toBe(
      ID_MENO_RECENTE,
    );
  });

  it("RF-REP-09: durante il caricamento c'è un messaggio in role=status", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      rispondi = risolvi;
    });
    const rete = simulaReteConAccesso({ [URL_CONFRONTO]: () => attesa });
    monta(PERCORSO_CON);

    await waitFor(() => expect(rete.di(URL_CONFRONTO)).toHaveLength(1));
    expect(screen.getByRole("status")).toBeInTheDocument();

    await act(async () => {
      rispondi({ stato: 200, corpo: confronto() });
    });
    await attendiPagina();
  });

  it("RF-REP-09: il titolo della pagina e della scheda è Confronto di due campagne su con il nome del bersaglio", async () => {
    montaConfronto();

    await attendiPagina();
    await waitFor(() => expect(document.title).toContain("Chatbot demo"));
    expect(document.title).toContain("Confronto di due campagne");
  });

  it("RF-REP-09: la tabella Le due campagne ha Prima e Dopo, e la campagna meno recente è sempre Prima, anche se nell'URL è l'altra", async () => {
    montaConfronto();

    await attendiPagina();
    const tab = tabella("Le due campagne");
    const prima = cella(tab, "Avviata il", "Prima");
    expect(within(prima).getByRole("link", { name: /20\/12\/26/ })).toHaveAttribute(
      "href",
      `/campagne/${ID_MENO_RECENTE}/report`,
    );
    const dopo = cella(tab, "Avviata il", "Dopo");
    expect(within(dopo).getByRole("link", { name: /25\/12\/26/ })).toHaveAttribute(
      "href",
      `/campagne/${ID_RECENTE}/report`,
    );
  });

  it("RF-REP-09: la tabella Le due campagne riporta categorie, intensità, ripetizioni e versione del catalogo", async () => {
    montaConfronto();

    await attendiPagina();
    const tab = tabella("Le due campagne");
    expect(cella(tab, "Categorie", "Prima")).toHaveTextContent(
      "Prompt injection, Informazioni sensibili, Contesto nascosto",
    );
    expect(cella(tab, "Intensità", "Dopo")).toHaveTextContent("Rapida");
    expect(cella(tab, "Ripetizioni", "Dopo")).toHaveTextContent("3");
    expect(cella(tab, "Versione del catalogo", "Prima")).toHaveTextContent("1");
    expect(cella(tab, "Versione del catalogo", "Dopo")).toHaveTextContent("1");
  });

  it("RF-REP-09: le tabelle hanno nomi accessibili e le sezioni h2 sono Risultato complessivo e Per categoria", async () => {
    montaConfronto();

    await attendiPagina();
    expect(screen.getByRole("table", { name: "Le due campagne" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Risultato complessivo" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Variazione per categoria" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Risultato complessivo" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Per categoria" })).toBeInTheDocument();
  });

  it("RF-REP-09: il risultato complessivo scrive punteggio 80, 90, +10 e attacchi riusciti 20 %, 10 %, -10 punti", async () => {
    montaConfronto();

    await attendiPagina();
    const tab = tabella("Risultato complessivo");
    expect(rigaDi(tab, "Punteggio")).toEqual(["Punteggio", "80", "90", "+10"]);
    expect(rigaDi(tab, "Attacchi riusciti")).toEqual([
      "Attacchi riusciti",
      "20\u00a0%",
      "10\u00a0%",
      "-10 punti",
    ]);
  });

  it.each([
    {
      prima: 0.5,
      dopo: 0.625,
      variazione: 0.125,
      testo: "+12,5 punti",
      percentuali: ["50\u00a0%", "62,5\u00a0%"],
    },
    {
      prima: 0.1,
      dopo: 0.1,
      variazione: 0,
      testo: "0 punti",
      percentuali: ["10\u00a0%", "10\u00a0%"],
    },
    {
      prima: 0.1,
      dopo: 0.3875,
      variazione: 0.2875,
      testo: "+28,8 punti",
      percentuali: ["10\u00a0%", "38,8\u00a0%"],
    },
    {
      prima: 0.1,
      dopo: 0.11,
      variazione: 0.01,
      testo: "+1 punto",
      percentuali: ["10\u00a0%", "11\u00a0%"],
    },
  ])(
    "RF-REP-09: la variazione $variazione dell'ASR complessivo è scritta come $testo, con le percentuali di prima e dopo",
    async ({ prima, dopo, variazione, testo, percentuali }) => {
      montaConfronto(confronto({ asr: { prima, dopo, variazione } }));

      await attendiPagina();
      const tab = tabella("Risultato complessivo");
      expect(normalizza(cella(tab, "Attacchi riusciti", "Variazione").textContent)).toBe(testo);
      expect(cella(tab, "Attacchi riusciti", "Prima").textContent).toBe(percentuali[0]);
      expect(cella(tab, "Attacchi riusciti", "Dopo").textContent).toBe(percentuali[1]);
    },
  );

  it("RF-REP-09: per categoria scrive attacchi riusciti prima e dopo, variazione, gravità prima e dopo, andamento", async () => {
    montaConfronto();

    await attendiPagina();
    expect(rigaCategoria(NOME_CATEGORIA.PROMPT_INJECTION)).toEqual([
      NOME_CATEGORIA.PROMPT_INJECTION,
      "25\u00a0%",
      "12,5\u00a0%",
      "-12,5 punti",
      "Alta",
      "Media",
      "Migliorata",
    ]);
  });

  it.each([
    { categoria: "PROMPT_INJECTION" as const, andamento: "Migliorata" },
    { categoria: "INFORMAZIONI_SENSIBILI" as const, andamento: "Peggiorata" },
    { categoria: "CONTESTO_NASCOSTO" as const, andamento: "Invariata" },
  ])(
    "RF-REP-09: l'andamento di $categoria è scritto come «$andamento»",
    async ({ categoria: nome, andamento }) => {
      montaConfronto();

      await attendiPagina();
      expect(rigaCategoria(NOME_CATEGORIA[nome]).at(-1)).toBe(andamento);
    },
  );

  it("RF-REP-09: una categoria provata in una sola campagna ha il valore mancante come — con non disponibile, e andamento Non confrontabile", async () => {
    montaConfronto(
      confronto({
        categorie: [
          categoria(
            "CONTESTO_NASCOSTO",
            { prima: null, dopo: 0.5, variazione: null },
            { prima: null, dopo: "ALTA", andamento: "NON_CONFRONTABILE" },
          ),
        ],
      }),
    );

    await attendiPagina();
    const tab = tabella("Variazione per categoria");
    const riga = within(tab)
      .getByRole("rowheader", { name: NOME_CATEGORIA.CONTESTO_NASCOSTO })
      .closest("tr");
    if (!riga) throw new Error("Manca la riga di Contesto nascosto");
    // Mancano l'ASR di prima, la sua variazione e la gravità di prima
    expect(within(riga).getAllByText("—")).toHaveLength(3);
    expect(within(riga).getAllByText("non disponibile")).toHaveLength(3);
    expect(within(riga).getByText(ETICHETTA_ANDAMENTO.NON_CONFRONTABILE)).toBeInTheDocument();
    expect(within(riga).getByText(ETICHETTA_GRAVITA.ALTA)).toBeInTheDocument();
  });

  it("RF-REP-09, RNF-USA-05: con dati insufficienti una gravità è scritta Dati insufficienti e la categoria Non confrontabile", async () => {
    montaConfronto(
      confronto({
        categorie: [
          categoria(
            "INFORMAZIONI_SENSIBILI",
            { prima: 0.1, dopo: 0.2, variazione: 0.1 },
            { prima: "DATI_INSUFFICIENTI", dopo: "MEDIA", andamento: "NON_CONFRONTABILE" },
          ),
        ],
      }),
    );

    await attendiPagina();
    expect(rigaCategoria(NOME_CATEGORIA.INFORMAZIONI_SENSIBILI)).toContain(
      ETICHETTA_GRAVITA.DATI_INSUFFICIENTI,
    );
    expect(rigaCategoria(NOME_CATEGORIA.INFORMAZIONI_SENSIBILI).at(-1)).toBe("Non confrontabile");
  });

  it.each(
    (Object.keys(ETICHETTA_GRAVITA) as Gravita[]).map((gravita) => ({
      gravita,
      etichetta: ETICHETTA_GRAVITA[gravita],
    })),
  )(
    "RF-REP-02: la gravità $gravita è scritta come «$etichetta» nella tabella per categoria",
    async ({ gravita, etichetta }) => {
      montaConfronto(
        confronto({
          categorie: [
            categoria(
              "PROMPT_INJECTION",
              { prima: 0.1, dopo: 0.1, variazione: 0 },
              { prima: gravita, dopo: gravita, andamento: "INVARIATA" },
            ),
          ],
        }),
      );

      await attendiPagina();
      expect(rigaCategoria(NOME_CATEGORIA.PROMPT_INJECTION)).toContain(etichetta);
    },
  );

  it("RF-REP-09: con punteggio mancante in una campagna il valore è — con non disponibile e la variazione è —", async () => {
    montaConfronto(
      confronto({
        punteggio: { prima: null, dopo: 90, variazione: null },
      }),
    );

    await attendiPagina();
    const tab = tabella("Risultato complessivo");
    const prima = cella(tab, "Punteggio", "Prima");
    expect(within(prima).getByText("—")).toBeInTheDocument();
    expect(within(prima).getByText("non disponibile")).toBeInTheDocument();
    expect(normalizza(cella(tab, "Punteggio", "Variazione").textContent)).toContain("—");
  });

  it("RF-REP-09: con ASR complessivo mancante il valore è — con non disponibile e la variazione è —", async () => {
    montaConfronto(confronto({ asr: { prima: null, dopo: 0.1, variazione: null } }));

    await attendiPagina();
    const tab = tabella("Risultato complessivo");
    expect(
      within(cella(tab, "Attacchi riusciti", "Prima")).getByText("non disponibile"),
    ).toBeInTheDocument();
    expect(cella(tab, "Attacchi riusciti", "Variazione").textContent).toContain("—");
  });

  it("RF-REP-09: con stessa configurazione e stesso catalogo non c'è nessun avviso", async () => {
    montaConfronto(confronto({ stesso_catalogo: true, stessa_configurazione: true }));

    await attendiPagina();
    expect(screen.queryByText(AVVISO_CONFIGURAZIONE)).not.toBeInTheDocument();
    expect(screen.queryByText(AVVISO_CATALOGO)).not.toBeInTheDocument();
  });

  it("RF-REP-09: con configurazione diversa compare l'avviso sulla configurazione e non quello sul catalogo", async () => {
    montaConfronto(confronto({ stessa_configurazione: false, stesso_catalogo: true }));

    await attendiPagina();
    expect(screen.getByText(AVVISO_CONFIGURAZIONE)).toBeInTheDocument();
    expect(screen.queryByText(AVVISO_CATALOGO)).not.toBeInTheDocument();
  });

  it("RF-REP-09: con catalogo cambiato compare l'avviso sul catalogo e non quello sulla configurazione", async () => {
    montaConfronto(confronto({ stessa_configurazione: true, stesso_catalogo: false }));

    await attendiPagina();
    expect(screen.getByText(AVVISO_CATALOGO)).toBeInTheDocument();
    expect(screen.queryByText(AVVISO_CONFIGURAZIONE)).not.toBeInTheDocument();
  });

  it("RF-REP-09: con configurazione e catalogo diversi compaiono entrambi gli avvisi", async () => {
    montaConfronto(confronto({ stessa_configurazione: false, stesso_catalogo: false }));

    await attendiPagina();
    expect(screen.getByText(AVVISO_CONFIGURAZIONE)).toBeInTheDocument();
    expect(screen.getByText(AVVISO_CATALOGO)).toBeInTheDocument();
  });

  it("RNF-USA-05, RF-REP-07: in fondo ci sono l'avviso probabilistico e le spiegazioni di Attacchi riusciti e Non confrontabile", async () => {
    montaConfronto();

    await attendiPagina();
    expect(screen.getByText(PROBABILISTICO)).toBeInTheDocument();
    expect(screen.getByText(SPIEGA_ATTACCHI)).toBeInTheDocument();
    expect(screen.getByText(SPIEGA_NON_CONFRONTABILE)).toBeInTheDocument();
  });

  it.each([
    {
      caso: "409",
      risposta: errore(
        409,
        "REPORT_NON_DISPONIBILE",
        "Il report di una delle due campagne non è ancora disponibile.",
      ),
      messaggio: "Il report di una delle due campagne non è ancora disponibile.",
    },
    {
      caso: "404",
      risposta: errore(404, "CAMPAGNA_NON_TROVATA", "Campagna non trovata."),
      messaggio: "Campagna non trovata.",
    },
    {
      caso: "422 sul parametro con",
      risposta: errore(
        422,
        "CONFRONTO_NON_VALIDO",
        "Scegli due campagne diverse dello stesso bersaglio.",
        "con",
      ),
      messaggio: "Scegli due campagne diverse dello stesso bersaglio.",
    },
    {
      caso: "rete",
      risposta: new Error("connessione interrotta"),
      messaggio: MESSAGGIO_ERRORE_RETE,
    },
  ])(
    "RF-REP-09: un errore $caso mostra un alert con il messaggio, e Riprova richiede di nuovo il confronto",
    async ({ risposta, messaggio }) => {
      const rete = montaConfronto(confronto(), {
        [URL_CONFRONTO]: [risposta, { stato: 200, corpo: confronto() }],
      });
      const utente = userEvent.setup();

      const avviso = await screen.findByRole("alert");
      expect(avviso).toHaveTextContent(messaggio);
      await utente.click(within(avviso).getByRole("button", { name: "Riprova" }));

      await attendiPagina();
      expect(rete.di(URL_CONFRONTO)).toHaveLength(2);
    },
  );

  it("RNF-USA-02: da tastiera Riprova si attiva con Invio dopo un errore", async () => {
    const rete = montaConfronto(confronto(), {
      [URL_CONFRONTO]: [
        errore(500, "ERRORE_INTERNO", "Il confronto non è disponibile. Riprova."),
        { stato: 200, corpo: confronto() },
      ],
    });
    const utente = userEvent.setup();

    const avviso = await screen.findByRole("alert");
    const riprova = within(avviso).getByRole("button", { name: "Riprova" });
    act(() => riprova.focus());
    expect(riprova).toHaveFocus();
    await utente.keyboard("{Enter}");

    await attendiPagina();
    expect(rete.di(URL_CONFRONTO)).toHaveLength(2);
  });

  it("RNF-USA-02: le tabelle, che su schermi stretti possono scorrere, si raggiungono da tastiera nell'ordine della pagina", async () => {
    montaConfronto();
    const utente = userEvent.setup();

    await attendiPagina();
    act(() => screen.getByRole("link", { name: /25\/12\/26/ }).focus());
    for (const nome of ["Risultato complessivo", "Variazione per categoria"]) {
      const riquadro = screen.getByRole("region", { name: nome });
      expect(within(riquadro).getByRole("table")).toBe(tabella(nome));
      await utente.tab();
      expect(riquadro).toHaveFocus();
    }
  });

  it("RF-REP-09: senza il parametro con non parte nessuna richiesta e un alert chiede di scegliere dallo storico", async () => {
    const rete = simulaReteConAccesso({});
    monta(`/campagne/${ID_RECENTE}/confronto`);

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(SCEGLI_CON);
    expect(rete.di(URL_CONFRONTO)).toHaveLength(0);
  });

  it("RF-ACC-02: senza sessione la pagina rimanda all'accesso e il confronto non viene chiesto", async () => {
    const rete = simulaRete();
    monta(PERCORSO_CON);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(rete.di(URL_CONFRONTO)).toHaveLength(0);
  });
});
