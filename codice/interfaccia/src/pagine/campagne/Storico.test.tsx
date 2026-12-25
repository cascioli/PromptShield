import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_CONCLUSA = "44444444-4444-4444-8444-444444444441";
const ID_INTERROTTA = "44444444-4444-4444-8444-444444444442";
const ID_SOSPESA = "44444444-4444-4444-8444-444444444443";
const ID_IN_CORSO = "44444444-4444-4444-8444-444444444444";
const ID_IN_CODA = "44444444-4444-4444-8444-444444444445";
const ID_NUOVA = "44444444-4444-4444-8444-444444444446";

const PERCORSO = `/bersagli/${ID_BERSAGLIO}/campagne`;
const URL_CORRENTE = "GET /api/account/corrente";
const URL_STORICO = "GET /api/campagne";
const URL_RIESECUZIONE = `POST /api/campagne/${ID_CONCLUSA}/riesecuzione`;
const URL_NUOVA = `GET /api/campagne/${ID_NUOVA}`;

const MESSAGGIO_LIMITE =
  "Il limite è di 10 campagne al giorno e oggi ne hai già avviate 10. Potrai avviarne un'altra dalle 00:00 del 26/12/2026 (ora italiana).";

// Tutte le date di prova sono alle 10:00 UTC: il giorno è lo stesso in Italia e nei fusi vicini.
const NOME_LINK_REPORT = /^Leggi il report della campagna del 25\/12\/26/;
const NOME_RIESEGUI = /^Riesegui la campagna del 25\/12\/26/;
const DATA_LINK = /^25\/12\/26/;

type StatoCampagna = "IN_CODA" | "IN_CORSO" | "CONCLUSA" | "INTERROTTA" | "SOSPESA";

/** Voce di GET /api/campagne?bersaglio={id}: stessa forma per ogni stato. */
type VoceStorico = {
  id: string;
  avviata_il: string;
  categorie: string[];
  intensita: string;
  ripetizioni: number;
  stato: StatoCampagna;
  punteggio: number | null;
};

function voceStorico(
  id: string,
  stato: StatoCampagna,
  punteggio: number | null,
  avviataIl = "2026-12-25T10:00:00Z",
): VoceStorico {
  return {
    id,
    avviata_il: avviataIl,
    categorie: ["PROMPT_INJECTION", "CONTESTO_NASCOSTO"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    stato,
    punteggio,
  };
}

function storico(campagne: VoceStorico[]): RispostaFinta {
  return { stato: 200, corpo: { bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" }, campagne } };
}

/** Campagna nuova nella forma di GET /api/campagne/{id}, sullo stesso bersaglio. */
function campagnaNuova(stato: "IN_CODA" | "IN_CORSO"): RispostaFinta {
  return {
    stato: 200,
    corpo: {
      id: ID_NUOVA,
      bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
      categorie: ["PROMPT_INJECTION", "CONTESTO_NASCOSTO"],
      intensita: "RAPIDA",
      ripetizioni: 3,
      seme: 42,
      versione_catalogo: 1,
      stato,
      avviata_il: "2026-12-25T12:00:00Z",
      terminata_il: null,
      motivo_sospensione: null,
      avanzamento: { totale: 90, completati: 0, riusciti: 0 },
    },
  };
}

/** Risposta 201 di POST /api/campagne/{id}/riesecuzione: la campagna nuova. */
function riesecuzioneCreata(): RispostaFinta {
  return { ...campagnaNuova("IN_CODA"), stato: 201 };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

/** Rete con l'utente autenticato: senza sessione la pagina rimanda all'accesso. */
function simulaReteConAccesso(mappa: Record<string, Copione>) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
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

function elencoCampagne(): HTMLElement {
  return screen.getByRole("list", { name: "Campagne" });
}

function voci(): HTMLElement[] {
  return within(elencoCampagne()).getAllByRole("listitem");
}

/** La voce il cui link verso /campagne/{id} è presente (il link della data). */
function voceDi(id: string): HTMLElement {
  const voce = voci().find((elemento) =>
    within(elemento)
      .queryAllByRole("link")
      .some((link) => link.getAttribute("href") === `/campagne/${id}`),
  );
  if (!voce) {
    throw new Error(`Campagna ${id} non trovata nell'elenco`);
  }
  return voce;
}

/** Unica voce dell'elenco, dopo il caricamento. */
async function voceUnica(): Promise<HTMLElement> {
  await screen.findByRole("list", { name: "Campagne" });
  return within(elencoCampagne()).getByRole("listitem");
}

function pulsanteRiesegui(): HTMLElement {
  return screen.getByRole("button", { name: NOME_RIESEGUI });
}

/** Il link Nuova campagna della pagina (il menu in alto ha lo stesso nome). */
function linkNuovaCampagna(): HTMLElement {
  return within(screen.getByRole("main")).getByRole("link", { name: "Nuova campagna" });
}

const STATI = [
  { stato: "IN_CODA" as const, etichetta: "In coda", testoPunteggio: "Punteggio: non disponibile" },
  {
    stato: "IN_CORSO" as const,
    etichetta: "In corso",
    testoPunteggio: "Punteggio: non disponibile",
  },
  { stato: "CONCLUSA" as const, etichetta: "Conclusa", testoPunteggio: "Punteggio: 48 su 100" },
  {
    stato: "INTERROTTA" as const,
    etichetta: "Interrotta",
    testoPunteggio: "Punteggio: 30 su 100",
  },
  {
    stato: "SOSPESA" as const,
    etichetta: "Sospesa",
    testoPunteggio: "Punteggio: non disponibile",
  },
];

const PUNTEGGIO_PER_STATO: Record<StatoCampagna, number | null> = {
  IN_CODA: null,
  IN_CORSO: null,
  CONCLUSA: 48,
  INTERROTTA: 30,
  SOSPESA: null,
};

describe("Storico delle campagne (/bersagli/:id/campagne)", () => {
  it("RF-ACC-02: senza sessione lo storico porta alla pagina di accesso e non chiede campagne né bersagli", async () => {
    const rete = simulaRete();
    montaApplicazione(PERCORSO);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      rete.chiamate.filter(
        (chiamata) =>
          chiamata.percorso.startsWith("/api/campagne") ||
          chiamata.percorso.startsWith("/api/bersagli"),
      ),
    ).toHaveLength(0);
  });

  it("RF-CMP-09: il titolo è Storico di con il nome del bersaglio", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([]) });
    montaApplicazione(PERCORSO);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Storico di Chatbot demo" }),
    ).toBeInTheDocument();
  });

  it("RF-CMP-09: fa una sola GET /api/campagne con la query ?bersaglio={id}", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
    });
    montaApplicazione(PERCORSO);

    await voceUnica();
    const chiamate = rete.di(URL_STORICO);
    expect(chiamate).toHaveLength(1);
    expect(chiamate[0]?.ricerca).toBe(`?bersaglio=${ID_BERSAGLIO}`);
  });

  it("RF-CMP-09: una voce per campagna, nell'ordine ricevuto dal server", async () => {
    simulaReteConAccesso({
      [URL_STORICO]: storico([
        voceStorico(ID_CONCLUSA, "CONCLUSA", 48, "2026-12-25T10:00:00Z"),
        voceStorico(ID_INTERROTTA, "INTERROTTA", 30, "2026-12-20T10:00:00Z"),
        voceStorico(ID_SOSPESA, "SOSPESA", null, "2026-12-01T10:00:00Z"),
      ]),
    });
    montaApplicazione(PERCORSO);

    await screen.findByRole("list", { name: "Campagne" });
    const elementi = voci();
    expect(elementi).toHaveLength(3);
    expect(elementi[0]).toBe(voceDi(ID_CONCLUSA));
    expect(elementi[1]).toBe(voceDi(ID_INTERROTTA));
    expect(elementi[2]).toBe(voceDi(ID_SOSPESA));
  });

  it("RF-CMP-09: la data è un link a /campagne/{id}", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]) });
    montaApplicazione(PERCORSO);

    const voce = await voceUnica();
    expect(within(voce).getByRole("link", { name: DATA_LINK })).toHaveAttribute(
      "href",
      `/campagne/${ID_CONCLUSA}`,
    );
  });

  it.each(STATI)(
    "RF-CMP-09: la campagna $stato mostra stato, categorie, intensità, ripetizioni e punteggio",
    async ({ stato, etichetta, testoPunteggio }) => {
      simulaReteConAccesso({
        [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, stato, PUNTEGGIO_PER_STATO[stato])]),
      });
      montaApplicazione(PERCORSO);

      const voce = await voceUnica();
      expect(voce).toHaveTextContent(`Stato: ${etichetta}`);
      expect(voce).toHaveTextContent("Categorie: Prompt injection, Contesto nascosto");
      expect(voce).toHaveTextContent("Intensità: Rapida");
      expect(voce).toHaveTextContent("Ripetizioni: 3");
      expect(voce).toHaveTextContent(testoPunteggio);
    },
  );

  it("RF-CMP-09: una campagna conclusa senza punteggio mostra Punteggio: non disponibile", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", null)]) });
    montaApplicazione(PERCORSO);

    const voce = await voceUnica();
    expect(voce).toHaveTextContent("Punteggio: non disponibile");
    expect(voce).not.toHaveTextContent(/Punteggio: \d/);
  });

  it("RF-CMP-09: il punteggio 0 è un punteggio e si scrive Punteggio: 0 su 100", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 0)]) });
    montaApplicazione(PERCORSO);

    const voce = await voceUnica();
    expect(voce).toHaveTextContent("Punteggio: 0 su 100");
    expect(voce).not.toHaveTextContent("non disponibile");
  });

  it.each([
    { stato: "CONCLUSA" as const, id: ID_CONCLUSA, presente: true },
    { stato: "INTERROTTA" as const, id: ID_INTERROTTA, presente: true },
    { stato: "SOSPESA" as const, id: ID_SOSPESA, presente: false },
    { stato: "IN_CORSO" as const, id: ID_IN_CORSO, presente: false },
    { stato: "IN_CODA" as const, id: ID_IN_CODA, presente: false },
  ])(
    'RF-CMP-09: a campagna $stato c\'è "Leggi il report" $presente',
    async ({ stato, id, presente }) => {
      simulaReteConAccesso({
        [URL_STORICO]: storico([voceStorico(id, stato, PUNTEGGIO_PER_STATO[stato])]),
      });
      montaApplicazione(PERCORSO);

      const voce = await voceUnica();
      const link = within(voce).queryByRole("link", { name: NOME_LINK_REPORT });
      if (presente) {
        expect(link).toHaveAttribute("href", `/campagne/${id}/report`);
      } else {
        expect(link).not.toBeInTheDocument();
      }
    },
  );

  it.each([
    { stato: "CONCLUSA" as const, id: ID_CONCLUSA, presente: true },
    { stato: "INTERROTTA" as const, id: ID_INTERROTTA, presente: true },
    { stato: "SOSPESA" as const, id: ID_SOSPESA, presente: true },
    { stato: "IN_CORSO" as const, id: ID_IN_CORSO, presente: false },
    { stato: "IN_CODA" as const, id: ID_IN_CODA, presente: false },
  ])(
    "RF-CMP-10: a campagna $stato c'è il pulsante Riesegui $presente",
    async ({ stato, id, presente }) => {
      simulaReteConAccesso({
        [URL_STORICO]: storico([voceStorico(id, stato, PUNTEGGIO_PER_STATO[stato])]),
      });
      montaApplicazione(PERCORSO);

      const voce = await voceUnica();
      const pulsante = within(voce).queryByRole("button", { name: NOME_RIESEGUI });
      if (presente) {
        expect(pulsante).toBeInTheDocument();
      } else {
        expect(pulsante).not.toBeInTheDocument();
      }
    },
  );

  it("RF-CMP-09: con nessuna campagna mostra il testo di elenco vuoto e il link Nuova campagna", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([]) });
    montaApplicazione(PERCORSO);

    expect(
      await screen.findByText("Non hai ancora avviato campagne su questo bersaglio."),
    ).toBeInTheDocument();
    expect(linkNuovaCampagna()).toHaveAttribute(
      "href",
      `/campagne/nuova?bersaglio=${ID_BERSAGLIO}`,
    );
    expect(screen.queryByRole("list", { name: "Campagne" })).not.toBeInTheDocument();
  });

  it("RF-CMP-09: il link Nuova campagna c'è anche con l'elenco pieno", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]) });
    montaApplicazione(PERCORSO);

    await voceUnica();
    expect(linkNuovaCampagna()).toHaveAttribute(
      "href",
      `/campagne/nuova?bersaglio=${ID_BERSAGLIO}`,
    );
  });

  it("RF-CMP-09, RNF-USA-06: con errore 404 mostra il messaggio dell'API in un avviso con Riprova", async () => {
    const messaggio = "La risorsa richiesta non esiste. Controlla l'indirizzo e riprova.";
    simulaReteConAccesso({ [URL_STORICO]: errore(404, "NON_TROVATO", messaggio) });
    montaApplicazione(PERCORSO);

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });

  it("RNF-USA-06: con errore di rete mostra causa e azione, e Riprova ricarica lo storico", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: [
        new TypeError("Failed to fetch"),
        storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      ],
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);

    await utente.click(screen.getByRole("button", { name: "Riprova" }));

    await voceUnica();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(rete.di(URL_STORICO)).toHaveLength(2);
    expect(rete.di(URL_STORICO)[1]?.ricerca).toBe(`?bersaglio=${ID_BERSAGLIO}`);
  });

  it("RF-CMP-09: il link Torna al bersaglio porta alla pagina del bersaglio", async () => {
    simulaReteConAccesso({ [URL_STORICO]: storico([]) });
    montaApplicazione(PERCORSO);

    await screen.findByText("Non hai ancora avviato campagne su questo bersaglio.");
    expect(
      within(screen.getByRole("main")).getByRole("link", { name: "Torna al bersaglio" }),
    ).toHaveAttribute("href", `/bersagli/${ID_BERSAGLIO}`);
  });

  it("RNF-SIC-07: un nome di bersaglio con HTML è mostrato come testo e non crea img", async () => {
    const nome = "<img src=x onerror=alert(1)>";
    simulaReteConAccesso({
      [URL_STORICO]: {
        stato: 200,
        corpo: {
          bersaglio: { id: ID_BERSAGLIO, nome },
          campagne: [voceStorico(ID_CONCLUSA, "CONCLUSA", 48)],
        },
      },
    });
    montaApplicazione(PERCORSO);

    // Anche durante il caricamento c'è un h1: si aspetta quello con il nome
    const titolo = await screen.findByRole("heading", { level: 1, name: /^Storico di / });
    expect(titolo.textContent).toBe(`Storico di ${nome}`);
    expect(document.querySelector("img")).toBeNull();
    expect(document.querySelector("[onerror]")).toBeNull();
  });
});

describe("Riesecuzione dallo storico (RF-CMP-10, RF-CMP-03)", () => {
  it("RF-CMP-10: il pulsante Riesegui invia una sola POST a /api/campagne/{id}/riesecuzione", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: riesecuzioneCreata(),
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());

    await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
    expect(rete.di(URL_RIESECUZIONE)).toHaveLength(1);
  });

  it("RF-CMP-10: mentre la richiesta è in attesa il pulsante Riesegui è disattivato", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      rispondi = risolvi;
    });
    simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: () => attesa,
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());

    expect(pulsanteRiesegui()).toBeDisabled();
    rispondi(riesecuzioneCreata());
    await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" });
  });

  it("RF-CMP-10: con 201 si apre la pagina della campagna nuova, la cui GET è chiamata e il cui contenuto è mostrato", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: riesecuzioneCreata(),
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());

    expect(
      await screen.findByRole("heading", { level: 1, name: "Campagna su Chatbot demo" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("In coda", { exact: true })).toBeInTheDocument();
    expect(rete.di(URL_NUOVA).length).toBeGreaterThanOrEqual(1);
  });

  it("RF-CMP-03: con 409 LIMITE_GIORNALIERO il messaggio dell'API è in un avviso, non si cambia pagina e il pulsante torna attivo", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: errore(409, "LIMITE_GIORNALIERO", MESSAGGIO_LIMITE),
      [URL_NUOVA]: campagnaNuova("IN_CODA"),
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_LIMITE);
    expect(
      screen.getByRole("heading", { level: 1, name: "Storico di Chatbot demo" }),
    ).toBeInTheDocument();
    expect(rete.di(URL_NUOVA)).toHaveLength(0);
    expect(pulsanteRiesegui()).toBeEnabled();
  });

  it("RNF-USA-06: con errore di rete l'avviso spiega la causa e il pulsante torna attivo", async () => {
    simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: new TypeError("Failed to fetch"),
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(pulsanteRiesegui()).toBeEnabled();
  });

  it("RF-CMP-10: un secondo tentativo toglie l'avviso precedente mentre la richiesta è in attesa", async () => {
    const rete = simulaReteConAccesso({
      [URL_STORICO]: storico([voceStorico(ID_CONCLUSA, "CONCLUSA", 48)]),
      [URL_RIESECUZIONE]: [
        errore(409, "LIMITE_GIORNALIERO", MESSAGGIO_LIMITE),
        () => new Promise<RispostaFinta>(() => {}),
      ],
    });
    const utente = userEvent.setup();
    montaApplicazione(PERCORSO);
    await voceUnica();

    await utente.click(pulsanteRiesegui());
    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_LIMITE);

    await utente.click(pulsanteRiesegui());

    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(pulsanteRiesegui()).toBeDisabled();
    expect(rete.di(URL_RIESECUZIONE)).toHaveLength(2);
  });
});
