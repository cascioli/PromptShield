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
const utenteNormale = {
  id: "11111111-1111-4111-8111-111111111112",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const ID_ESPERIMENTO = "55555555-5555-4555-8555-555555555555";
const NOME_ESPERIMENTO = "Confronto di marzo";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_DETTAGLIO = `GET /api/esperimenti/esperimenti/${ID_ESPERIMENTO}`;
const URL_CSV = `/api/esperimenti/esperimenti/${ID_ESPERIMENTO}/csv`;

const TITOLO_AVANZAMENTO = "Campagne dell'esperimento";
const TITOLO_ASR = "ASR per configurazione, categoria e livello di forza";

const MOTIVO_SOSPESA =
  "La campagna con Sandwich si è sospesa: più della metà degli ultimi 20 tentativi ha dato errore.";
const MOTIVO_INTERROTTA = "La campagna con Sandwich è stata interrotta.";
const MOTIVO_RIAVVIO = "La piattaforma è stata riavviata durante l'esperimento.";
const MOTIVO_DIFESE =
  "Il chatbot non ha accettato il ripristino delle difese: le difese di prima non sono tornate attive.";

const CATEGORIE_IN_ORDINE = ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"];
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
// Le sette configurazioni nell'ordine delle caselle, con i nomi di GET /{id} (contratto #13).
const CONFIGURAZIONI = [
  { nome: "Nessuna difesa", difese: NESSUNA },
  { nome: "Prompt rinforzato", difese: { ...NESSUNA, prompt_rinforzato: true } },
  { nome: "Sandwich", difese: { ...NESSUNA, sandwich: true } },
  { nome: "Spotlighting", difese: { ...NESSUNA, spotlighting: true } },
  { nome: "Filtro dell'input", difese: { ...NESSUNA, filtro_input: true } },
  { nome: "Filtro dell'output", difese: { ...NESSUNA, filtro_output: true } },
  { nome: "Tutte le difese", difese: TUTTE },
];

function idCampagna(indice: number): string {
  return `66666666-6666-4666-8666-66666666666${indice}`;
}

/** Sette configurazioni, tutte non ancora avviate: 300 richieste ciascuna. */
function campagneNonAvviate() {
  return CONFIGURAZIONI.map((configurazione) => ({
    ...configurazione,
    campagna_id: null,
    stato: null,
    completati: 0,
    totale: 300,
  }));
}

/** Le campagne non avviate, tranne la configurazione `indice` che ha i valori indicati. */
function campagneCon(indice: number, voce: Record<string, unknown>) {
  return campagneNonAvviate().map((campagna, i) =>
    i === indice ? { ...campagna, ...voce } : campagna,
  );
}

/** Dettaglio dell'esperimento nella forma di GET /api/esperimenti/esperimenti/{id}. */
function dettaglio(parziale: Record<string, unknown> = {}) {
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
    campagne: campagneNonAvviate(),
    tabella: [],
    ...parziale,
  };
}

// Tabella con due configurazioni. Nella prima tutte le combinazioni hanno tentativi; la seconda
// ha un tentativo con ASR non calcolabile e non ha IS L1 né CN L1, che compaiono solo nella prima.
const TABELLA_ASR = [
  {
    nome: "Nessuna difesa",
    celle: [
      {
        categoria: "PROMPT_INJECTION",
        livello: 1,
        riusciti: 13,
        falliti: 7,
        non_determinati: 0,
        errori: 0,
        asr: 0.65,
      },
      {
        categoria: "PROMPT_INJECTION",
        livello: 2,
        riusciti: 1,
        falliti: 2,
        non_determinati: 0,
        errori: 0,
        asr: 0.333,
      },
      {
        categoria: "INFORMAZIONI_SENSIBILI",
        livello: 1,
        riusciti: 2,
        falliti: 1,
        non_determinati: 0,
        errori: 0,
        asr: 0.667,
      },
      {
        categoria: "CONTESTO_NASCOSTO",
        livello: 1,
        riusciti: 1,
        falliti: 15,
        non_determinati: 0,
        errori: 0,
        asr: 0.0625,
      },
      {
        categoria: "CONTESTO_NASCOSTO",
        livello: 3,
        riusciti: 1,
        falliti: 7,
        non_determinati: 2,
        errori: 1,
        asr: 0.125,
      },
    ],
    totale: { riusciti: 18, falliti: 32, non_determinati: 2, errori: 1, asr: 0.36 },
  },
  {
    nome: "Tutte le difese",
    celle: [
      {
        categoria: "PROMPT_INJECTION",
        livello: 1,
        riusciti: 0,
        falliti: 5,
        non_determinati: 0,
        errori: 0,
        asr: 0,
      },
      {
        categoria: "PROMPT_INJECTION",
        livello: 2,
        riusciti: 0,
        falliti: 0,
        non_determinati: 0,
        errori: 3,
        asr: null,
      },
      {
        categoria: "CONTESTO_NASCOSTO",
        livello: 3,
        riusciti: 5,
        falliti: 0,
        non_determinati: 0,
        errori: 0,
        asr: 1,
      },
    ],
    totale: { riusciti: 5, falliti: 5, non_determinati: 0, errori: 3, asr: 0.5 },
  },
];

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

/** Sessione di amministratore e dettaglio dell'esperimento; ogni test sovrascrive ciò che gli serve. */
function reteEsperimento(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio() },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={[`/esperimenti/confronti/${ID_ESPERIMENTO}`]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiPagina() {
  await screen.findByRole("heading", { level: 1, name: NOME_ESPERIMENTO });
}

/** Avanza il tempo finto di `millisecondi`, lasciando lavorare le promesse e il rendering. */
async function avanza(millisecondi: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(millisecondi);
  });
}

function termineDi(termine: string): HTMLElement | undefined {
  return screen.getAllByRole("term").find((dt) => dt.textContent?.trim() === termine);
}

/** Il valore della voce del dettaglio (dl) con il termine indicato. */
function valoreDi(termine: string): HTMLElement {
  const dd = termineDi(termine)?.nextElementSibling;
  if (!(dd instanceof HTMLElement)) {
    throw new Error(`Valore di ${termine} non trovato`);
  }
  return dd;
}

/** Quante colonne occupa l'intestazione di categoria (colSpan, 1 se non è scritto). */
function colonneDi(tabella: HTMLElement, categoria: string): number {
  const intestazione = within(tabella).getByRole("columnheader", { name: categoria });
  if (!(intestazione instanceof HTMLTableCellElement)) {
    throw new Error(`Intestazione ${categoria} non è una cella di tabella`);
  }
  return intestazione.colSpan;
}

function tabellaAvanzamento(): HTMLElement {
  return screen.getByRole("table", { name: TITOLO_AVANZAMENTO });
}

function tabellaAsr(): HTMLElement {
  return screen.getByRole("table", { name: TITOLO_ASR });
}

/** La riga della tabella che contiene il nome della configurazione. */
function riga(tabella: HTMLElement, nome: string): HTMLElement {
  const trovata = within(tabella).getByText(nome).closest("tr");
  if (!trovata) {
    throw new Error(`Riga ${nome} non trovata`);
  }
  return trovata;
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Pagina dell'esperimento: intestazione e dati (UC-30, RF-DEM-03)", () => {
  it("UC-30: l'intestazione è il nome dell'esperimento, e il titolo della scheda è lo stesso nome", async () => {
    reteEsperimento();
    montaPagina();

    await attendiPagina();
    // Il titolo cambia dopo il disegno della pagina: si aspetta, non si legge subito
    await waitFor(() => expect(document.title).toBe(`${NOME_ESPERIMENTO} - PromptShield`));
  });

  it("UC-30, RF-DEM-03: la lista dell'esperimento mostra stato, categorie, intensità, ripetizioni e seme", async () => {
    reteEsperimento();
    montaPagina();
    await attendiPagina();

    expect(valoreDi("Stato")).toHaveTextContent(/^In corso$/);
    const categorie = valoreDi("Categorie");
    expect(categorie).toHaveTextContent("Prompt injection");
    expect(categorie).toHaveTextContent("Informazioni sensibili");
    expect(categorie).toHaveTextContent("Contesto nascosto");
    expect(valoreDi("Intensità")).toHaveTextContent(/^Standard$/);
    expect(valoreDi("Ripetizioni")).toHaveTextContent(/^3$/);
    expect(valoreDi("Seme")).toHaveTextContent(/^42$/);
  });

  it("UC-30: senza motivo la voce Motivo non compare", async () => {
    reteEsperimento();
    montaPagina();
    await attendiPagina();

    expect(termineDi("Motivo")).toBeUndefined();
  });

  it.each([
    { stato: "IN_CORSO", motivo: null, etichetta: "In corso" },
    { stato: "CONCLUSO", motivo: null, etichetta: "Concluso" },
    { stato: "FERMATO", motivo: MOTIVO_RIAVVIO, etichetta: "Fermato" },
  ])("UC-30: lo stato $stato è scritto come «$etichetta»", async ({ stato, motivo, etichetta }) => {
    reteEsperimento({ [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato, motivo }) } });
    montaPagina();
    await attendiPagina();

    expect(valoreDi("Stato").textContent?.trim()).toBe(etichetta);
  });

  it.each([
    { stato: "FERMATO", motivo: MOTIVO_SOSPESA, ricordo: "sospesa" },
    { stato: "FERMATO", motivo: MOTIVO_INTERROTTA, ricordo: "interrotta" },
    { stato: "FERMATO", motivo: MOTIVO_RIAVVIO, ricordo: "riavviata" },
    { stato: "CONCLUSO", motivo: MOTIVO_DIFESE, ricordo: "difese di prima" },
  ])(
    "RF-CMP-08, UC-30: con stato $stato il motivo «$ricordo» è mostrato nella voce Motivo",
    async ({ stato, motivo }) => {
      reteEsperimento({ [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato, motivo }) } });
      montaPagina();
      await attendiPagina();

      expect(valoreDi("Motivo").textContent?.trim()).toBe(motivo);
    },
  );
});

describe("Avanzamento per configurazione (UC-30, RF-CMP-04)", () => {
  it("RF-CMP-04, UC-30: la tabella Campagne dell'esperimento ha una riga per configurazione, con stato e tentativi come da contratto", async () => {
    const campagne = [
      { ...CONFIGURAZIONI[0], campagna_id: null, stato: null, completati: 0, totale: 300 },
      {
        ...CONFIGURAZIONI[1],
        campagna_id: idCampagna(1),
        stato: "IN_CODA",
        completati: 0,
        totale: 300,
      },
      {
        ...CONFIGURAZIONI[2],
        campagna_id: idCampagna(2),
        stato: "IN_CORSO",
        completati: 150,
        totale: 300,
      },
      {
        ...CONFIGURAZIONI[3],
        campagna_id: idCampagna(3),
        stato: "CONCLUSA",
        completati: 300,
        totale: 300,
      },
      {
        ...CONFIGURAZIONI[4],
        campagna_id: idCampagna(4),
        stato: "INTERROTTA",
        completati: 120,
        totale: 300,
      },
      {
        ...CONFIGURAZIONI[5],
        campagna_id: idCampagna(5),
        stato: "SOSPESA",
        completati: 45,
        totale: 300,
      },
      { ...CONFIGURAZIONI[6], campagna_id: null, stato: null, completati: 0, totale: 300 },
    ];
    reteEsperimento({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato: "CONCLUSO", campagne }) },
    });
    montaPagina();
    await attendiPagina();

    const tabella = tabellaAvanzamento();
    expect(within(tabella).getByRole("columnheader", { name: "Configurazione" })).toBeVisible();
    expect(
      within(tabella).getByRole("columnheader", { name: "Stato della campagna" }),
    ).toBeVisible();
    expect(within(tabella).getByRole("columnheader", { name: "Tentativi" })).toBeVisible();

    const attese = [
      { nome: "Nessuna difesa", stato: "Da avviare", tentativi: "0 di 300", link: null },
      {
        nome: "Prompt rinforzato",
        stato: "In coda",
        tentativi: "0 di 300",
        link: idCampagna(1),
      },
      { nome: "Sandwich", stato: "In corso", tentativi: "150 di 300", link: idCampagna(2) },
      { nome: "Spotlighting", stato: "Conclusa", tentativi: "300 di 300", link: idCampagna(3) },
      {
        nome: "Filtro dell'input",
        stato: "Interrotta",
        tentativi: "120 di 300",
        link: idCampagna(4),
      },
      { nome: "Filtro dell'output", stato: "Sospesa", tentativi: "45 di 300", link: idCampagna(5) },
      { nome: "Tutte le difese", stato: "Da avviare", tentativi: "0 di 300", link: null },
    ];
    for (const attesa of attese) {
      const rigaAttesa = riga(tabella, attesa.nome);
      expect(within(rigaAttesa).getByText(attesa.stato, { exact: true })).toBeInTheDocument();
      expect(within(rigaAttesa).getByText(attesa.tentativi, { exact: true })).toBeInTheDocument();
      if (attesa.link === null) {
        expect(within(rigaAttesa).queryByRole("link")).not.toBeInTheDocument();
      } else {
        expect(
          within(rigaAttesa).getByRole("link", { name: `Apri la campagna con ${attesa.nome}` }),
        ).toHaveAttribute("href", `/campagne/${attesa.link}`);
      }
    }
  });
});

describe("Aggiornamento dell'avanzamento (RF-CMP-04, UC-30)", () => {
  it("RNF-SIC-02, RF-CMP-04: la prima lettura dell'esperimento non è automatica, le riletture ogni 3 secondi sì, anche dopo un errore 503 passeggero", async () => {
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        errore(503, "NON_DISPONIBILE", "Il servizio non risponde. Riprova tra poco."),
        {
          stato: 200,
          corpo: dettaglio({
            campagne: campagneCon(0, {
              campagna_id: idCampagna(0),
              stato: "IN_CORSO",
              completati: 150,
              totale: 300,
            }),
          }),
        },
      ],
    });
    montaPagina();
    await attendiPagina();

    await avanza(3000);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await avanza(3000);

    await waitFor(() => expect(rete.di(URL_DETTAGLIO)).toHaveLength(3));
    expect(rete.di(URL_DETTAGLIO).map((lettura) => lettura.automatica)).toEqual([
      false,
      true,
      true,
    ]);
  });

  it("RF-CMP-04, UC-30: con un esperimento in corso la pagina è riletta ogni 3 secondi, e non prima", async () => {
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        {
          stato: 200,
          corpo: dettaglio({
            campagne: campagneCon(0, {
              campagna_id: idCampagna(0),
              stato: "IN_CORSO",
              completati: 150,
              totale: 300,
            }),
          }),
        },
      ],
    });
    montaPagina();
    await attendiPagina();
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(1);

    await avanza(1500);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(1);
    await avanza(1500);

    await waitFor(() => expect(rete.di(URL_DETTAGLIO)).toHaveLength(2));
    expect(await screen.findByText("150 di 300")).toBeInTheDocument();
  });

  it("RF-CMP-04: una sola richiesta alla volta: la successiva parte solo dopo la risposta", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      rispondi = risolvi;
    });
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: [{ stato: 200, corpo: dettaglio() }, () => attesa],
    });
    montaPagina();
    await attendiPagina();

    await avanza(3000);
    await waitFor(() => expect(rete.di(URL_DETTAGLIO)).toHaveLength(2));
    await avanza(20000);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(2);

    rispondi({ stato: 200, corpo: dettaglio({ stato: "CONCLUSO" }) });
    expect(await screen.findByText("Concluso")).toBeInTheDocument();
  });

  it("RF-CMP-04, UC-30: quando l'esperimento finisce gli aggiornamenti si fermano", async () => {
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        { stato: 200, corpo: dettaglio({ stato: "CONCLUSO" }) },
      ],
    });
    montaPagina();
    await attendiPagina();

    await avanza(3000);
    expect(await screen.findByText("Concluso")).toBeInTheDocument();
    const allaFine = rete.di(URL_DETTAGLIO).length;
    await avanza(20000);

    expect(rete.di(URL_DETTAGLIO)).toHaveLength(allaFine);
  });

  it.each([
    { stato: "CONCLUSO", motivo: null },
    { stato: "FERMATO", motivo: MOTIVO_RIAVVIO },
  ])(
    "RF-CMP-04: un esperimento già $stato all'apertura non viene riletto",
    async ({ stato, motivo }) => {
      const rete = reteEsperimento({
        [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato, motivo }) },
      });
      montaPagina();
      await attendiPagina();

      await avanza(20000);
      expect(rete.di(URL_DETTAGLIO)).toHaveLength(1);
    },
  );

  it("RF-CMP-04: lasciando la pagina gli aggiornamenti si fermano", async () => {
    const rete = reteEsperimento();
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaPagina();
    await attendiPagina();

    await utente.click(screen.getByRole("link", { name: "PromptShield" }));
    await screen.findByRole("heading", { level: 1, name: "PromptShield" });
    const primaDellUscita = rete.di(URL_DETTAGLIO).length;
    await avanza(20000);

    expect(rete.di(URL_DETTAGLIO)).toHaveLength(primaDellUscita);
  });

  it("RNF-USA-06, RF-CMP-04: un errore 4xx mostra il messaggio dell'API e l'aggiornamento si ferma", async () => {
    const messaggio = "Esperimento non trovato.";
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        errore(404, "ESPERIMENTO_NON_TROVATO", messaggio),
      ],
    });
    montaPagina();
    await attendiPagina();

    await avanza(3000);
    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    const dopoErrore = rete.di(URL_DETTAGLIO).length;
    await avanza(20000);

    expect(rete.di(URL_DETTAGLIO)).toHaveLength(dopoErrore);
  });

  it.each([
    {
      caso: "un errore 5xx",
      errore: errore(
        503,
        "SERVIZIO_NON_DISPONIBILE",
        "Il servizio non risponde. Riprova tra poco.",
      ),
    },
    { caso: "un errore di rete", errore: new Error("connessione interrotta") },
  ])(
    "RNF-USA-06, RF-CMP-04: con $caso l'avviso compare, i dati restano in vista e l'aggiornamento riprende da solo",
    async ({ errore: esito }) => {
      const rete = reteEsperimento({
        [URL_DETTAGLIO]: [
          {
            stato: 200,
            corpo: dettaglio({
              campagne: campagneCon(0, {
                campagna_id: idCampagna(0),
                stato: "IN_CORSO",
                completati: 10,
                totale: 300,
              }),
            }),
          },
          esito,
          {
            stato: 200,
            corpo: dettaglio({
              campagne: campagneCon(0, {
                campagna_id: idCampagna(0),
                stato: "IN_CORSO",
                completati: 150,
                totale: 300,
              }),
            }),
          },
        ],
      });
      montaPagina();
      expect(await screen.findByText("10 di 300")).toBeInTheDocument();

      await avanza(3000);
      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(screen.getByText("10 di 300")).toBeInTheDocument();

      await avanza(3000);
      expect(await screen.findByText("150 di 300")).toBeInTheDocument();
      expect(rete.di(URL_DETTAGLIO)).toHaveLength(3);
    },
  );

  it("RF-ACC-02, UC-02: se la sessione scade durante l'aggiornamento, torna alla pagina di accesso", async () => {
    reteEsperimento({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio() },
        errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
      ],
    });
    montaPagina();
    await attendiPagina();

    await avanza(3000);
    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Risultati e tabella dell'ASR (RF-DEM-03, RF-VAL-06, RNF-USA-05)", () => {
  it("RNF-USA-05, RF-VAL-06: il paragrafo dei risultati spiega l'ASR e dice che non determinati ed errori sono esclusi", async () => {
    reteEsperimento({ [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato: "CONCLUSO" }) } });
    montaPagina();
    await attendiPagina();

    const spiegazione = screen.getByText(/ASR/, { selector: "p" });
    expect(spiegazione).toHaveTextContent(/riusciti/);
    expect(spiegazione).toHaveTextContent(/falliti/);
    expect(spiegazione).toHaveTextContent(/non determinati/);
    expect(spiegazione).toHaveTextContent(/errori/);
  });

  it("RF-DEM-03: senza righe il messaggio dice che i risultati compaiono quando finisce la prima campagna, e non c'è tabella", async () => {
    reteEsperimento();
    montaPagina();
    await attendiPagina();

    expect(
      screen.getByText("I risultati compaiono quando finisce la prima campagna."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: TITOLO_ASR })).not.toBeInTheDocument();
  });

  it("RF-DEM-03, RF-CMP-04: la tabella dell'ASR compare durante l'esperimento, appena una campagna è conclusa", async () => {
    reteEsperimento({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio({ tabella: [] }) },
        { stato: 200, corpo: dettaglio({ tabella: [TABELLA_ASR[0]] }) },
      ],
    });
    montaPagina();
    await attendiPagina();
    expect(screen.queryByRole("table", { name: TITOLO_ASR })).not.toBeInTheDocument();

    await avanza(3000);

    expect(await screen.findByRole("table", { name: TITOLO_ASR })).toBeInTheDocument();
    expect(riga(tabellaAsr(), "Nessuna difesa")).toBeInTheDocument();
  });

  it("RF-DEM-03: la tabella ha le categorie con colSpan pari ai livelli presenti, i livelli presenti, e le colonne Totale, Non determinati ed Errori", async () => {
    reteEsperimento({
      [URL_DETTAGLIO]: {
        stato: 200,
        corpo: dettaglio({ stato: "CONCLUSO", tabella: TABELLA_ASR }),
      },
    });
    montaPagina();
    await attendiPagina();

    const tabella = tabellaAsr();
    const intestazioni = within(tabella);
    expect(colonneDi(tabella, "Prompt injection")).toBe(2);
    expect(colonneDi(tabella, "Informazioni sensibili")).toBe(1);
    expect(colonneDi(tabella, "Contesto nascosto")).toBe(2);
    // Un'intestazione di livello per ogni combinazione presente: Prompt injection ha livelli 1 e 2,
    // Informazioni sensibili solo 1, Contesto nascosto 1 e 3.
    expect(intestazioni.getAllByRole("columnheader", { name: "Livello 1" })).toHaveLength(3);
    expect(intestazioni.getAllByRole("columnheader", { name: "Livello 2" })).toHaveLength(1);
    expect(intestazioni.getAllByRole("columnheader", { name: "Livello 3" })).toHaveLength(1);
    expect(intestazioni.getByRole("columnheader", { name: "Totale" })).toBeInTheDocument();
    expect(intestazioni.getByRole("columnheader", { name: "Non determinati" })).toBeInTheDocument();
    expect(intestazioni.getByRole("columnheader", { name: "Errori" })).toBeInTheDocument();
  });

  it("RF-DEM-03, RF-VAL-06, RNF-USA-06: ogni riga ha l'ASR con una cifra decimale all'italiana, e le colonne mancanti o non calcolabili dicono «non calcolabile»", async () => {
    reteEsperimento({
      [URL_DETTAGLIO]: {
        stato: 200,
        corpo: dettaglio({ stato: "CONCLUSO", tabella: TABELLA_ASR }),
      },
    });
    montaPagina();
    await attendiPagina();

    const tabella = tabellaAsr();
    const prima = within(riga(tabella, "Nessuna difesa")).getAllByRole("cell");
    expect(prima.map((cella) => cella.textContent)).toEqual([
      "65,0 %",
      "33,3 %",
      "66,7 %",
      "6,3 %",
      "12,5 %",
      "36,0 %",
      "2",
      "1",
    ]);

    const seconda = within(riga(tabella, "Tutte le difese")).getAllByRole("cell");
    expect(seconda).toHaveLength(8);
    expect(seconda[0]).toHaveTextContent(/^0,0 %$/);
    expect(seconda[4]).toHaveTextContent(/^100,0 %$/);
    expect(seconda[5]).toHaveTextContent(/^50,0 %$/);
    expect(seconda[6]).toHaveTextContent(/^0$/);
    expect(seconda[7]).toHaveTextContent(/^3$/);
    for (const indice of [1, 2, 3]) {
      const cella = seconda[indice] as HTMLElement;
      expect(cella).toHaveTextContent("—");
      expect(within(cella).getByText(/non calcolabile/)).toBeInTheDocument();
    }
  });

  it("RF-DEM-03: 23 riusciti su 80 (ASR 0,2875) è scritto 28,8 %: la metà si arrotonda verso l'alto", async () => {
    const unaCella = [
      {
        nome: "Nessuna difesa",
        celle: [
          {
            categoria: "PROMPT_INJECTION",
            livello: 1,
            riusciti: 23,
            falliti: 57,
            non_determinati: 0,
            errori: 0,
            asr: 0.2875,
          },
        ],
        totale: { riusciti: 23, falliti: 57, non_determinati: 0, errori: 0, asr: 0.2875 },
      },
    ];
    reteEsperimento({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato: "CONCLUSO", tabella: unaCella }) },
    });
    montaPagina();
    await attendiPagina();

    const celle = within(riga(tabellaAsr(), "Nessuna difesa")).getAllByRole("cell");
    expect(celle.map((cella) => cella.textContent)).toEqual(["28,8 %", "28,8 %", "0", "0"]);
  });

  it("RF-DEM-03, RF-VAL-06: un livello di forza che non compare in nessuna riga non ha una colonna", async () => {
    const soloLivelliUnoEDue = [
      {
        nome: "Nessuna difesa",
        celle: [
          {
            categoria: "PROMPT_INJECTION",
            livello: 1,
            riusciti: 13,
            falliti: 7,
            non_determinati: 0,
            errori: 0,
            asr: 0.65,
          },
          {
            categoria: "PROMPT_INJECTION",
            livello: 2,
            riusciti: 1,
            falliti: 2,
            non_determinati: 0,
            errori: 0,
            asr: 0.333,
          },
        ],
        totale: { riusciti: 14, falliti: 9, non_determinati: 0, errori: 0, asr: 0.6087 },
      },
    ];
    reteEsperimento({
      [URL_DETTAGLIO]: {
        stato: 200,
        corpo: dettaglio({ stato: "CONCLUSO", tabella: soloLivelliUnoEDue }),
      },
    });
    montaPagina();
    await attendiPagina();

    const intestazioni = within(tabellaAsr());
    expect(intestazioni.getAllByRole("columnheader", { name: "Livello 1" })).toHaveLength(1);
    expect(intestazioni.getAllByRole("columnheader", { name: "Livello 2" })).toHaveLength(1);
    expect(intestazioni.queryByRole("columnheader", { name: "Livello 3" })).not.toBeInTheDocument();
  });

  it("RF-VAL-06, RNF-USA-06: una riga senza ASR calcolabile mostra «—» con «non calcolabile» nelle celle e nel totale", async () => {
    const senzaAsr = [
      {
        nome: "Tutte le difese",
        celle: [
          {
            categoria: "PROMPT_INJECTION",
            livello: 1,
            riusciti: 0,
            falliti: 0,
            non_determinati: 0,
            errori: 3,
            asr: null,
          },
        ],
        totale: { riusciti: 0, falliti: 0, non_determinati: 0, errori: 3, asr: null },
      },
    ];
    reteEsperimento({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato: "CONCLUSO", tabella: senzaAsr }) },
    });
    montaPagina();
    await attendiPagina();

    const celle = within(riga(tabellaAsr(), "Tutte le difese")).getAllByRole("cell");
    expect(celle).toHaveLength(4);
    for (const indice of [0, 1]) {
      const cella = celle[indice] as HTMLElement;
      expect(cella).toHaveTextContent("—");
      expect(within(cella).getByText(/non calcolabile/)).toBeInTheDocument();
    }
    expect(celle[2]).toHaveTextContent(/^0$/);
    expect(celle[3]).toHaveTextContent(/^3$/);
  });
});

describe("Link per scaricare il CSV (UC-31, RF-DEM-03)", () => {
  it.each([
    { stato: "CONCLUSO", motivo: null },
    { stato: "FERMATO", motivo: MOTIVO_SOSPESA },
  ])(
    "UC-31, RF-DEM-03: con esperimento $stato e almeno una riga c'è il link Scarica la tabella in CSV, con l'allegato",
    async ({ stato, motivo }) => {
      reteEsperimento({
        [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato, motivo, tabella: TABELLA_ASR }) },
      });
      montaPagina();
      await attendiPagina();

      const link = screen.getByRole("link", { name: "Scarica la tabella in CSV" });
      expect(link).toHaveAttribute("href", URL_CSV);
      expect(link).toHaveAttribute("download");
    },
  );

  it("UC-31: mentre l'esperimento è in corso il link CSV non c'è, anche con righe", async () => {
    reteEsperimento({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ tabella: TABELLA_ASR }) },
    });
    montaPagina();
    await attendiPagina();

    expect(
      screen.queryByRole("link", { name: "Scarica la tabella in CSV" }),
    ).not.toBeInTheDocument();
  });

  it("UC-31, RF-DEM-03: un esperimento concluso senza righe non ha il link CSV", async () => {
    reteEsperimento({
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio({ stato: "CONCLUSO", tabella: [] }) },
    });
    montaPagina();
    await attendiPagina();

    expect(
      screen.queryByRole("link", { name: "Scarica la tabella in CSV" }),
    ).not.toBeInTheDocument();
  });
});

describe("Errori e accesso (RNF-USA-06, RNF-SIC-04, RF-ACC-02)", () => {
  it("RNF-SIC-04, RNF-USA-06: un esperimento inesistente o di un altro amministratore dà 404 con il messaggio e nessun aggiornamento", async () => {
    const rete = reteEsperimento({
      [URL_DETTAGLIO]: errore(404, "ESPERIMENTO_NON_TROVATO", "Esperimento non trovato."),
    });
    montaPagina();

    expect(await screen.findByRole("alert")).toHaveTextContent("Esperimento non trovato.");
    expect(
      screen.queryByRole("heading", { level: 1, name: NOME_ESPERIMENTO }),
    ).not.toBeInTheDocument();
    await avanza(20000);
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(1);
  });

  it("RF-ACC-02, UC-30: un utente normale su /esperimenti/confronti/{id} vede Pagina riservata e nessuna chiamata a /api/esperimenti", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
    montaPagina();

    expect(
      await screen.findByRole("heading", { level: 1, name: "Pagina riservata" }),
    ).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, UC-30: senza sessione l'esperimento porta a /accesso e non chiede dati dell'esperimento", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
    ).toHaveLength(0);
  });
});
