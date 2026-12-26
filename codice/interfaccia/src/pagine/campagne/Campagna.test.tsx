import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type RispostaFinta, simulaRete } from "../../prove/rete";

const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_CAMPAGNA = "44444444-4444-4444-8444-444444444444";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_CAMPAGNA = `GET /api/campagne/${ID_CAMPAGNA}`;
const URL_INTERRUZIONE = `POST /api/campagne/${ID_CAMPAGNA}/interruzione`;

type StatoCampagna = "IN_CODA" | "IN_CORSO" | "CONCLUSA" | "INTERROTTA" | "SOSPESA";

/** Campagna nella forma di GET /api/campagne/{id}; `avanzamento` è letto dai tentativi salvati. */
function campagna(stato: StatoCampagna, completati = 0, riusciti = 0) {
  const inCorso = stato === "IN_CODA" || stato === "IN_CORSO";
  return {
    id: ID_CAMPAGNA,
    bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
    categorie: ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    seme: 42,
    versione_catalogo: 1,
    stato,
    avviata_il: "2026-12-25T10:00:00Z",
    terminata_il: inCorso ? null : "2026-12-25T10:09:00Z",
    motivo_sospensione: null,
    avanzamento: { totale: 90, completati, riusciti },
  };
}

function rispostaCampagna(stato: StatoCampagna, completati = 0, riusciti = 0): RispostaFinta {
  return { stato: 200, corpo: campagna(stato, completati, riusciti) };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

/** Rete con l'utente autenticato: senza sessione la pagina rimanda all'accesso. */
function simulaReteConAccesso(mappa: Parameters<typeof simulaRete>[0]) {
  return simulaRete({
    [URL_CORRENTE]: {
      stato: 200,
      corpo: { id: "1", email: "utente@esempio.test", ruolo: "UTENTE" },
    },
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

function pulsanteInterrompi() {
  return screen.getByRole("button", { name: "Interrompi campagna" });
}

/** Avanza il tempo finto di `millisecondi`, lasciando lavorare le promesse e il rendering. */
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

describe("Campagna (/campagne/:id)", () => {
  it("RF-CMP-04: mostra il titolo Campagna su con il nome del bersaglio", async () => {
    simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 12, 3),
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" }),
    ).toBeInTheDocument();
  });

  it.each([
    { stato: "IN_CODA" as const, etichetta: "In coda" },
    { stato: "IN_CORSO" as const, etichetta: "In corso" },
    { stato: "CONCLUSA" as const, etichetta: "Conclusa" },
    { stato: "INTERROTTA" as const, etichetta: "Interrotta" },
    { stato: "SOSPESA" as const, etichetta: "Sospesa" },
  ])('RF-CMP-04: lo stato $stato è scritto come "$etichetta"', async ({ stato, etichetta }) => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByText(etichetta, { exact: true })).toBeInTheDocument();
  });

  it("RF-CMP-04: mostra la barra di avanzamento e i testi con tentativi completati e riusciti", async () => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 12, 3) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    const barra = await screen.findByRole("progressbar");
    expect(barra).toHaveAttribute("aria-valuenow", "12");
    expect(barra).toHaveAttribute("aria-valuemax", "90");
    expect(screen.getByText("12 tentativi completati su 90")).toBeInTheDocument();
    expect(screen.getByText("3 riusciti")).toBeInTheDocument();
  });

  it("RF-CMP-04: mostra la configurazione della campagna: categorie, intensità e ripetizioni", async () => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 0, 0) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
    // Gli stessi nomi sono anche nel glossario della pagina (RNF-USA-05): qui conta la configurazione
    const configurazione = screen.getByRole("heading", { name: "Configurazione" })
      .nextElementSibling as HTMLElement;
    expect(within(configurazione).getByText("Prompt injection")).toBeInTheDocument();
    expect(within(configurazione).getByText("Informazioni sensibili")).toBeInTheDocument();
    expect(within(configurazione).getByText("Contesto nascosto")).toBeInTheDocument();
    expect(within(configurazione).getByText("Rapida")).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveTextContent(/Ripetizioni\D{0,5}3(?!\d)/i);
  });

  it("RF-CMP-04: aggiorna l'avanzamento entro 5 secondi", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: [rispostaCampagna("IN_CORSO", 0, 0), rispostaCampagna("IN_CORSO", 12, 3)],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByText("0 tentativi completati su 90")).toBeInTheDocument();
    await avanza(5000);

    expect(await screen.findByText("12 tentativi completati su 90")).toBeInTheDocument();
    expect(rete.di(URL_CAMPAGNA).length).toBeGreaterThanOrEqual(2);
  });

  it("RF-CMP-04: smette di aggiornare quando la campagna è conclusa", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: [rispostaCampagna("IN_CORSO", 80, 10), rispostaCampagna("CONCLUSA", 90, 12)],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByText("In corso", { exact: true })).toBeInTheDocument();
    await avanza(5000);
    expect(await screen.findByText("Conclusa", { exact: true })).toBeInTheDocument();
    const dopoLaFine = rete.di(URL_CAMPAGNA).length;
    await avanza(20000);

    expect(rete.di(URL_CAMPAGNA)).toHaveLength(dopoLaFine);
  });

  it("RF-CMP-05: il pulsante Interrompi campagna è presente mentre la campagna è in coda o in corso", async () => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna("IN_CODA") });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByRole("button", { name: "Interrompi campagna" })).toBeEnabled();
  });

  it.each([{ stato: "CONCLUSA" as const }, { stato: "INTERROTTA" as const }])(
    "RF-CMP-05: a campagna $stato non c'è il pulsante Interrompi campagna",
    async ({ stato }) => {
      simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato) });
      montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
      expect(screen.queryByRole("button", { name: "Interrompi campagna" })).not.toBeInTheDocument();
    },
  );

  it("RF-CMP-05: con doppio clic l'interruzione parte una sola volta, il pulsante si disattiva e i tentativi restano", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 12, 3),
      [URL_INTERRUZIONE]: rispostaCampagna("IN_CORSO", 12, 3),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await utente.dblClick(await screen.findByRole("button", { name: "Interrompi campagna" }));

    expect(
      await screen.findByText(
        "Interruzione richiesta: la campagna termina dopo il tentativo in corso.",
      ),
    ).toBeInTheDocument();
    expect(pulsanteInterrompi()).toBeDisabled();
    expect(rete.di(URL_INTERRUZIONE)).toHaveLength(1);
    expect(screen.getByText("12 tentativi completati su 90")).toBeInTheDocument();
  });

  it("RF-CMP-04: un errore di rete durante l'aggiornamento mostra un avviso e l'aggiornamento riprende da solo", async () => {
    simulaReteConAccesso({
      [URL_CAMPAGNA]: [
        rispostaCampagna("IN_CORSO", 0, 0),
        new Error("connessione interrotta"),
        rispostaCampagna("IN_CORSO", 12, 3),
      ],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    expect(await screen.findByText("0 tentativi completati su 90")).toBeInTheDocument();

    await avanza(5000);
    expect(await screen.findByRole("alert")).toBeInTheDocument();

    await avanza(5000);
    expect(await screen.findByText("12 tentativi completati su 90")).toBeInTheDocument();
  });

  it("RF-CMP-04: una campagna inesistente mostra il messaggio dell'API", async () => {
    const messaggio = "Campagna non trovata.";
    simulaReteConAccesso({ [URL_CAMPAGNA]: errore(404, "CAMPAGNA_NON_TROVATA", messaggio) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });

  it("RF-CMP-04: lasciando la pagina gli aggiornamenti si fermano", async () => {
    const rete = simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 5, 1) });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    await screen.findByText("5 tentativi completati su 90");

    await utente.click(screen.getByRole("link", { name: "PromptShield" }));
    await screen.findByRole("heading", { level: 1, name: "PromptShield" });
    const primaDellUscita = rete.di(URL_CAMPAGNA).length;
    await avanza(20000);

    expect(rete.di(URL_CAMPAGNA)).toHaveLength(primaDellUscita);
  });

  it("RF-ACC-02: senza accesso non mostra la campagna e non chiede dati di campagne o bersagli", async () => {
    const rete = simulaRete();
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await waitFor(() => expect(rete.di(URL_CORRENTE)).toHaveLength(1));
    expect(
      screen.queryByRole("heading", { level: 1, name: "Campagna su Chatbot demo" }),
    ).not.toBeInTheDocument();
    expect(
      rete.chiamate.filter(
        (chiamata) =>
          chiamata.percorso.startsWith("/api/campagne") ||
          chiamata.percorso.startsWith("/api/bersagli"),
      ),
    ).toHaveLength(0);
  });

  it("RF-ACC-02, UC-02: se la sessione scade durante l'aggiornamento, torna alla pagina di accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: [
        { stato: 200, corpo: { id: "1", email: "utente@esempio.test", ruolo: "UTENTE" } },
        { stato: 401 },
      ],
      [URL_CAMPAGNA]: [
        rispostaCampagna("IN_CORSO", 12, 3),
        errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
      ],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    expect(await screen.findByText("12 tentativi completati su 90")).toBeInTheDocument();
    await avanza(5000);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it.each([{ stato: "CONCLUSA" as const }, { stato: "INTERROTTA" as const }])(
    "RF-REP-01: a campagna $stato c'è il link Leggi il report verso la pagina del report",
    async ({ stato }) => {
      simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato, 90, 12) });
      montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
      expect(screen.getByRole("link", { name: "Leggi il report" })).toHaveAttribute(
        "href",
        `/campagne/${ID_CAMPAGNA}/report`,
      );
    },
  );

  it.each([
    { stato: "IN_CODA" as const },
    { stato: "IN_CORSO" as const },
    { stato: "SOSPESA" as const },
  ])(
    "RF-REP-01: a campagna $stato non c'è il link Leggi il report, perché il report non esiste ancora",
    async ({ stato }) => {
      simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato) });
      montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
      expect(screen.queryByRole("link", { name: "Leggi il report" })).not.toBeInTheDocument();
    },
  );
});

describe("Campagna: riesecuzione, sospensione e storico (RF-CMP-03, 08, 09, 10)", () => {
  const ID_NUOVA = "55555555-5555-4555-8555-555555555555";
  const URL_RIESECUZIONE = `POST /api/campagne/${ID_CAMPAGNA}/riesecuzione`;
  const URL_NUOVA = `GET /api/campagne/${ID_NUOVA}`;
  const NOME_RIESEGUI = "Riesegui con la stessa configurazione";
  const MESSAGGIO_LIMITE =
    "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana).";
  const MOTIVO_SOSPENSIONE =
    "Più di 10 degli ultimi 20 tentativi sono finiti in errore. Ultimo errore: Il chatbot non ha risposto entro il tempo massimo. Controlla che sia attivo e riprova. Controlla il chatbot con il test di connessione, poi riesegui la campagna.";

  /** Campagna nuova, sullo stesso bersaglio, come la restituisce GET /api/campagne/{id}. */
  function campagnaNuova(stato: StatoCampagna): RispostaFinta {
    return { stato: 200, corpo: { ...campagna(stato), id: ID_NUOVA } };
  }

  /** Risposta 201 di POST /api/campagne/{id}/riesecuzione. */
  function riesecuzione(stato: StatoCampagna): RispostaFinta {
    return { stato: 201, corpo: { ...campagna(stato), id: ID_NUOVA } };
  }

  function campagnaSospesa(motivo: string): RispostaFinta {
    return { stato: 200, corpo: { ...campagna("SOSPESA", 20, 4), motivo_sospensione: motivo } };
  }

  function pulsanteRiesegui() {
    return screen.getByRole("button", { name: NOME_RIESEGUI });
  }

  it.each([
    { stato: "CONCLUSA" as const, presente: true },
    { stato: "INTERROTTA" as const, presente: true },
    { stato: "SOSPESA" as const, presente: true },
    { stato: "IN_CODA" as const, presente: false },
    { stato: "IN_CORSO" as const, presente: false },
  ])(
    "RF-CMP-10: a campagna $stato c'è il pulsante Riesegui con la stessa configurazione: $presente",
    async ({ stato, presente }) => {
      simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato) });
      montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
      const pulsante = screen.queryByRole("button", { name: NOME_RIESEGUI });
      if (presente) {
        expect(pulsante).toBeInTheDocument();
      } else {
        expect(pulsante).not.toBeInTheDocument();
      }
    },
  );

  it("RF-CMP-10: Riesegui invia una sola POST e apre la campagna nuova", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("CONCLUSA", 90, 12),
      [URL_RIESECUZIONE]: riesecuzione("IN_CODA"),
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    await screen.findByText("Conclusa", { exact: true });

    await utente.click(pulsanteRiesegui());

    expect(await screen.findByText("In coda", { exact: true })).toBeInTheDocument();
    expect(rete.di(URL_RIESECUZIONE)).toHaveLength(1);
    expect(rete.di(URL_NUOVA).length).toBeGreaterThanOrEqual(1);
  });

  it("RF-CMP-05, RF-CMP-10: dopo un'interruzione la campagna rieseguita non mostra Interruzione richiesta e si può interrompere", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: [rispostaCampagna("IN_CORSO", 12, 3), rispostaCampagna("INTERROTTA", 12, 3)],
      [URL_INTERRUZIONE]: rispostaCampagna("IN_CORSO", 12, 3),
      [URL_RIESECUZIONE]: riesecuzione("IN_CORSO"),
      [URL_NUOVA]: campagnaNuova("IN_CORSO"),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await utente.click(await screen.findByRole("button", { name: "Interrompi campagna" }));
    expect(await screen.findByText(/Interruzione richiesta/)).toBeInTheDocument();
    await avanza(3000);
    expect(await screen.findByText("Interrotta", { exact: true })).toBeInTheDocument();

    await utente.click(pulsanteRiesegui());
    await waitFor(() => expect(rete.di(URL_NUOVA)).toHaveLength(1));

    expect(await screen.findByRole("button", { name: "Interrompi campagna" })).toBeEnabled();
    expect(screen.queryByText(/Interruzione richiesta/)).not.toBeInTheDocument();
  });

  it("RF-CMP-10: mentre si carica la campagna nuova non restano i dati della precedente", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("INTERROTTA", 12, 3),
      [URL_RIESECUZIONE]: riesecuzione("IN_CODA"),
      [URL_NUOVA]: () => new Promise<RispostaFinta>(() => {}),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    expect(await screen.findByText("12 tentativi completati su 90")).toBeInTheDocument();

    await utente.click(pulsanteRiesegui());
    await waitFor(() => expect(rete.di(URL_NUOVA)).toHaveLength(1));

    expect(screen.queryByText("12 tentativi completati su 90")).not.toBeInTheDocument();
    expect(screen.queryByText("Interrotta", { exact: true })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Leggi il report" })).not.toBeInTheDocument();
  });

  it("RF-CMP-03, RF-CMP-10: con 409 LIMITE_GIORNALIERO il messaggio è in un avviso e la campagna resta quella di prima", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("CONCLUSA", 90, 12),
      [URL_RIESECUZIONE]: {
        stato: 409,
        corpo: {
          errore: { codice: "LIMITE_GIORNALIERO", messaggio: MESSAGGIO_LIMITE, campo: null },
        },
      },
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    await screen.findByText("Conclusa", { exact: true });

    await utente.click(pulsanteRiesegui());

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_LIMITE);
    expect(screen.getByText("Conclusa", { exact: true })).toBeInTheDocument();
    expect(rete.di(URL_RIESECUZIONE)).toHaveLength(1);
    expect(rete.di(URL_NUOVA)).toHaveLength(0);
  });

  it("RF-CMP-08: a campagna sospesa l'avviso role=alert dice Campagna sospesa e riporta il motivo", async () => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: campagnaSospesa(MOTIVO_SOSPENSIONE) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent("Campagna sospesa");
    expect(avviso).toHaveTextContent(MOTIVO_SOSPENSIONE);
  });

  it("RF-CMP-08: l'avviso di sospensione compare durante l'aggiornamento quando la campagna passa da In corso a Sospesa", async () => {
    simulaReteConAccesso({
      [URL_CAMPAGNA]: [rispostaCampagna("IN_CORSO", 15, 2), campagnaSospesa(MOTIVO_SOSPENSIONE)],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    expect(await screen.findByText("15 tentativi completati su 90")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await avanza(5000);

    expect(await screen.findByRole("alert")).toHaveTextContent("Campagna sospesa");
  });

  it.each([
    { stato: "CONCLUSA" as const },
    { stato: "INTERROTTA" as const },
    { stato: "IN_CORSO" as const },
    { stato: "IN_CODA" as const },
  ])("RF-CMP-08: a campagna $stato non c'è l'avviso di sospensione", async ({ stato }) => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna(stato) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("RF-CMP-09: il link Storico di Chatbot demo porta allo storico del bersaglio", async () => {
    simulaReteConAccesso({ [URL_CAMPAGNA]: rispostaCampagna("CONCLUSA", 90, 12) });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    expect(await screen.findByRole("link", { name: "Storico di Chatbot demo" })).toHaveAttribute(
      "href",
      `/bersagli/${ID_BERSAGLIO}/campagne`,
    );
  });
});

describe("Campagna: aggiornamenti automatici e sessione (RNF-SIC-02, RF-CMP-05)", () => {
  it("RNF-SIC-02: la prima lettura della campagna non è automatica, le riletture ogni 3 secondi sì, anche dopo un errore 503 passeggero", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: [
        rispostaCampagna("IN_CORSO", 0, 0),
        errore(503, "NON_DISPONIBILE", "Il servizio non risponde. Riprova tra poco."),
        rispostaCampagna("IN_CORSO", 12, 3),
      ],
    });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);
    expect(await screen.findByText("0 tentativi completati su 90")).toBeInTheDocument();

    await avanza(3000);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await avanza(3000);
    expect(await screen.findByText("12 tentativi completati su 90")).toBeInTheDocument();

    const letture = rete.di(URL_CAMPAGNA);
    expect(letture).toHaveLength(3);
    expect(letture.map((lettura) => lettura.automatica)).toEqual([false, true, true]);
  });

  it("RNF-SIC-02, RF-CMP-05: l'interruzione della campagna è un'azione dell'utente e non è marcata come automatica", async () => {
    const rete = simulaReteConAccesso({
      [URL_CAMPAGNA]: rispostaCampagna("IN_CORSO", 12, 3),
      [URL_INTERRUZIONE]: rispostaCampagna("IN_CORSO", 12, 3),
    });
    const utente = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    montaApplicazione(`/campagne/${ID_CAMPAGNA}`);

    await utente.click(await screen.findByRole("button", { name: "Interrompi campagna" }));
    expect(
      await screen.findByText(
        "Interruzione richiesta: la campagna termina dopo il tentativo in corso.",
      ),
    ).toBeInTheDocument();

    expect(rete.di(URL_INTERRUZIONE)).toHaveLength(1);
    expect(rete.di(URL_INTERRUZIONE)[0]?.automatica).toBe(false);
  });
});
