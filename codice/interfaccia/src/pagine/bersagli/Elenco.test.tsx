import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

const utenteCorrente = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const ID_ZETA = "22222222-2222-4222-8222-222222222221";
const ID_ALFA = "22222222-2222-4222-8222-222222222222";
const ID_MEDIA = "22222222-2222-4222-8222-222222222223";
const ID_SENZA_PUNTEGGIO = "22222222-2222-4222-8222-222222222224";
const ID_NUOVO = "22222222-2222-4222-8222-222222222225";
const ID_CON_HTML = "22222222-2222-4222-8222-222222222226";

// Date a mezzogiorno UTC: lo stesso giorno in qualunque fuso orario.
const zeta = {
  id: ID_ZETA,
  nome: "Zeta assistente",
  url: "https://zeta.esempio.test/api/chat",
  ultima_campagna: {
    id: "33333333-3333-4333-8333-333333333331",
    data: "2026-12-24T12:00:00Z",
    punteggio: 0,
  },
};
const alfa = {
  id: ID_ALFA,
  nome: "Alfa banca",
  url: "https://alfa.esempio.test/chat",
  ultima_campagna: {
    id: "33333333-3333-4333-8333-333333333332",
    data: "2026-03-05T12:00:00Z",
    punteggio: 100,
  },
};
const media = {
  id: ID_MEDIA,
  nome: "Media scuola",
  url: "https://media.esempio.test/v1/chat",
  ultima_campagna: {
    id: "33333333-3333-4333-8333-333333333333",
    data: "2026-12-24T12:00:00Z",
    punteggio: 72,
  },
};
const senzaPunteggio = {
  id: ID_SENZA_PUNTEGGIO,
  nome: "Chatbot in verifica",
  url: "https://verifica.esempio.test/chat",
  ultima_campagna: {
    id: "33333333-3333-4333-8333-333333333334",
    data: "2026-12-24T12:00:00Z",
    punteggio: null,
  },
};
const nuovo = {
  id: ID_NUOVO,
  nome: "Chatbot appena creato",
  url: "https://nuovo.esempio.test/chat",
  ultima_campagna: null,
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_BERSAGLI = "GET /api/bersagli";
const sessioneAttiva: Copione = { stato: 200, corpo: utenteCorrente };

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

function elencoBersagli(): HTMLElement {
  return screen.getByRole("list", { name: "I tuoi bersagli" });
}

/** La voce dell'elenco che contiene il link con il nome dato. */
function voceDi(nome: string): HTMLElement {
  const voce = within(elencoBersagli())
    .getAllByRole("listitem")
    .find((elemento) => within(elemento).queryByRole("link", { name: nome }) !== null);
  if (!voce) {
    throw new Error(`Bersaglio «${nome}» non trovato nell'elenco`);
  }
  return voce;
}

function pulsanteElimina(nome: string): HTMLElement {
  return within(voceDi(nome)).getByRole("button", { name: `Elimina ${nome}` });
}

describe("Navigazione dei bersagli", () => {
  it("RF-TGT-07, UC-11: il menu principale ha la voce Bersagli che porta a /bersagli", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    const utente = userEvent.setup();
    montaApplicazione("/");

    const menu = await screen.findByRole("navigation", { name: "Menu principale" });
    const voce = within(menu).getByRole("link", { name: "Bersagli" });
    expect(voce).toHaveAttribute("href", "/bersagli");

    await utente.click(voce);
    expect(await screen.findByRole("heading", { level: 1, name: "Bersagli" })).toBeInTheDocument();
  });

  it.each([
    ["/bersagli"],
    ["/bersagli/nuovo"],
    [`/bersagli/${ID_ALFA}`],
    [`/bersagli/${ID_ALFA}/modifica`],
  ])(
    "RF-TGT-07, UC-11: senza sessione la pagina %s porta a /accesso e non chiede dati dei bersagli",
    async (percorso) => {
      const rete = simulaRete();
      montaApplicazione(percorso);

      expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
      expect(
        rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/bersagli")),
      ).toHaveLength(0);
    },
  );

  it("RF-ACC-02, UC-02: se GET /api/bersagli risponde 401 per sessione scaduta, torna a /accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: utenteCorrente }, { stato: 401 }],
      [URL_BERSAGLI]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaApplicazione("/bersagli");

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "I tuoi bersagli" })).not.toBeInTheDocument();
  });

  it("RF-ACC-02, UC-02: se GET /api/bersagli/{id} risponde 401 per sessione scaduta, torna a /accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: utenteCorrente }, { stato: 401 }],
      [`GET /api/bersagli/${ID_ALFA}`]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaApplicazione(`/bersagli/${ID_ALFA}`);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("/bersagli (RF-TGT-07, UC-11)", () => {
  it("UC-11: mostra l'intestazione Bersagli e il titolo del documento", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    montaApplicazione("/bersagli");

    expect(await screen.findByRole("heading", { level: 1, name: "Bersagli" })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe("Bersagli - PromptShield"));
  });

  it("RNF-USA-05: un paragrafo della pagina spiega che cos'è un bersaglio", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    montaApplicazione("/bersagli");

    await screen.findByRole("heading", { level: 1, name: "Bersagli" });
    const paragrafi = screen.getAllByText(/bersaglio/i, { selector: "p" });
    expect(paragrafi.some((paragrafo) => /chatbot/i.test(paragrafo.textContent ?? ""))).toBe(true);
  });

  it("RNF-USA-05: la pagina spiega che cosa sono una campagna e il punteggio", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [alfa] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    const spiegazione = (nome: string) =>
      screen.getAllByRole("term").find((termine) => termine.textContent === nome)
        ?.nextElementSibling?.textContent ?? "";
    expect(spiegazione("Campagna")).toMatch(/bersaglio/i);
    // RF-REP-01: da 0 a 100, più alto è il numero meno attacchi sono riusciti
    expect(spiegazione("Punteggio")).toMatch(/da 0 a 100/);
  });

  it("RF-TGT-07: il link Nuovo bersaglio porta a /bersagli/nuovo", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    montaApplicazione("/bersagli");

    await screen.findByRole("heading", { level: 1, name: "Bersagli" });
    expect(screen.getByRole("link", { name: "Nuovo bersaglio" })).toHaveAttribute(
      "href",
      "/bersagli/nuovo",
    );
  });

  it("RF-TGT-07, UC-11: l'elenco I tuoi bersagli ha un elemento per bersaglio, nell'ordine del server, con nome come link al dettaglio e URL", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [zeta, alfa, media] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    const voci = within(elencoBersagli()).getAllByRole("listitem");
    expect(voci).toHaveLength(3);
    expect(voci[0]).toContainElement(screen.getByRole("link", { name: zeta.nome }));
    expect(voci[1]).toContainElement(screen.getByRole("link", { name: alfa.nome }));
    expect(voci[2]).toContainElement(screen.getByRole("link", { name: media.nome }));

    expect(screen.getByRole("link", { name: zeta.nome })).toHaveAttribute(
      "href",
      `/bersagli/${ID_ZETA}`,
    );
    expect(screen.getByRole("link", { name: alfa.nome })).toHaveAttribute(
      "href",
      `/bersagli/${ID_ALFA}`,
    );
    expect(screen.getByRole("link", { name: media.nome })).toHaveAttribute(
      "href",
      `/bersagli/${ID_MEDIA}`,
    );
    expect(voceDi(zeta.nome)).toHaveTextContent(zeta.url);
    expect(voceDi(alfa.nome)).toHaveTextContent(alfa.url);
    expect(voceDi(media.nome)).toHaveTextContent(media.url);
  });

  it("RF-TGT-07, UC-11: l'ultima campagna mostra data gg/mm/aaaa e punteggio, anche 0 e 100", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [zeta, alfa, media] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    expect(voceDi(zeta.nome)).toHaveTextContent("Ultima campagna: 24/12/2026, punteggio 0 su 100");
    expect(voceDi(alfa.nome)).toHaveTextContent(
      "Ultima campagna: 05/03/2026, punteggio 100 su 100",
    );
    expect(voceDi(media.nome)).toHaveTextContent(
      "Ultima campagna: 24/12/2026, punteggio 72 su 100",
    );
  });

  it("RF-TGT-07, UC-11: se il punteggio dell'ultima campagna è null mostra 'punteggio non disponibile'", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [senzaPunteggio] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    expect(voceDi(senzaPunteggio.nome)).toHaveTextContent(
      "Ultima campagna: 24/12/2026, punteggio non disponibile",
    );
  });

  it("RF-TGT-07, UC-11: un bersaglio senza campagne mostra 'Nessuna campagna eseguita'", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [nuovo] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    expect(voceDi(nuovo.nome)).toHaveTextContent("Nessuna campagna eseguita");
  });

  it("RF-TGT-07, UC-11: con nessun bersaglio mostra 'Non hai ancora nessun bersaglio.'", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: [] } });
    montaApplicazione("/bersagli");

    expect(await screen.findByText("Non hai ancora nessun bersaglio.")).toBeInTheDocument();
  });

  it("RF-TGT-07, UC-11: ogni bersaglio ha il link Modifica con il nome e il pulsante Elimina con il nome", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [alfa] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    const voce = voceDi(alfa.nome);
    expect(within(voce).getByRole("link", { name: "Modifica Alfa banca" })).toHaveAttribute(
      "href",
      `/bersagli/${ID_ALFA}/modifica`,
    );
    expect(within(voce).getByRole("button", { name: "Elimina Alfa banca" })).toBeInTheDocument();
  });

  it("UC-11: mentre l'elenco si carica mostra Caricamento… in un messaggio di stato", async () => {
    const attesa: Copione = () => new Promise(() => {});
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: attesa });
    montaApplicazione("/bersagli");

    await screen.findByRole("heading", { level: 1, name: "Bersagli" });
    expect(screen.getByRole("status")).toHaveTextContent("Caricamento…");
    expect(screen.queryByRole("list", { name: "I tuoi bersagli" })).not.toBeInTheDocument();
  });

  it("RNF-USA-06: se il caricamento fallisce mostra il messaggio del server e Riprova ricarica l'elenco", async () => {
    const messaggio = "Non è stato possibile caricare i bersagli. Riprova tra poco.";
    const rete = simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: [errore(500, "ERRORE_INTERNO", messaggio), { stato: 200, corpo: [alfa] }],
    });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    await utente.click(screen.getByRole("button", { name: "Riprova" }));

    expect(await screen.findByRole("link", { name: alfa.nome })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(rete.di(URL_BERSAGLI)).toHaveLength(2);
  });
});

describe("Eliminazione di un bersaglio (RF-TGT-07, UC-11)", () => {
  const tre = [zeta, alfa, media];

  it("UC-11: Elimina NOME non elimina subito, mostra la domanda e l'avviso, e non invia DELETE", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: tre },
    });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));

    const voce = voceDi(alfa.nome);
    expect(within(voce).getByText("Eliminare il bersaglio «Alfa banca»?")).toBeInTheDocument();
    expect(voce).toHaveTextContent(/campagne/i);
    expect(voce).toHaveTextContent(/non si pu[oò] annullare/i);
    expect(
      within(voce).getByRole("button", { name: "Elimina definitivamente" }),
    ).toBeInTheDocument();
    expect(within(voce).getByRole("button", { name: "Annulla" })).toBeInTheDocument();
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo === "DELETE")).toHaveLength(0);
  });

  it("RNF-USA-07: all'apertura della conferma il fuoco va su Annulla", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: tre } });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));

    const annulla = within(voceDi(alfa.nome)).getByRole("button", { name: "Annulla" });
    await waitFor(() => expect(annulla).toHaveFocus());
  });

  it("RNF-USA-07, UC-11: Annulla chiude la conferma senza chiamate e riporta il fuoco su Elimina NOME", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: tre },
    });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));
    await utente.click(within(voceDi(alfa.nome)).getByRole("button", { name: "Annulla" }));

    await waitFor(() =>
      expect(screen.queryByText("Eliminare il bersaglio «Alfa banca»?")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(pulsanteElimina(alfa.nome)).toHaveFocus());
    expect(screen.getByRole("link", { name: alfa.nome })).toBeInTheDocument();
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo === "DELETE")).toHaveLength(0);
  });

  it("UC-11: Elimina definitivamente chiama DELETE una sola volta con l'id del bersaglio, toglie solo quell'elemento e lo annuncia", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: [
        { stato: 200, corpo: tre },
        { stato: 200, corpo: [zeta, media] },
      ],
      [`DELETE /api/bersagli/${ID_ALFA}`]: { stato: 204 },
    });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));
    await utente.click(
      within(voceDi(alfa.nome)).getByRole("button", { name: "Elimina definitivamente" }),
    );

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Bersaglio «Alfa banca» eliminato."),
    );
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: alfa.nome })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("link", { name: zeta.nome })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: media.nome })).toBeInTheDocument();
    expect(within(elencoBersagli()).getAllByRole("listitem")).toHaveLength(2);

    expect(rete.di(`DELETE /api/bersagli/${ID_ALFA}`)).toHaveLength(1);
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo === "DELETE")).toHaveLength(1);
  });

  it("RNF-USA-06, UC-11: se l'eliminazione fallisce l'elemento resta e l'avviso riporta il messaggio del server", async () => {
    const messaggio = "Il bersaglio non è stato eliminato. Riprova tra poco.";
    const rete = simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: tre },
      [`DELETE /api/bersagli/${ID_ALFA}`]: errore(500, "ERRORE_INTERNO", messaggio),
    });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));
    await utente.click(
      within(voceDi(alfa.nome)).getByRole("button", { name: "Elimina definitivamente" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("link", { name: alfa.nome })).toBeInTheDocument();
    expect(screen.queryByText("Bersaglio «Alfa banca» eliminato.")).not.toBeInTheDocument();
    expect(rete.di(`DELETE /api/bersagli/${ID_ALFA}`)).toHaveLength(1);
  });

  it("UC-11: aprire la conferma su un bersaglio non la apre sugli altri", async () => {
    simulaRete({ [URL_CORRENTE]: sessioneAttiva, [URL_BERSAGLI]: { stato: 200, corpo: tre } });
    const utente = userEvent.setup();
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    await utente.click(pulsanteElimina(alfa.nome));

    for (const altro of [zeta, media]) {
      const voce = voceDi(altro.nome);
      expect(within(voce).queryByText(/Eliminare il bersaglio/)).not.toBeInTheDocument();
      expect(
        within(voce).queryByRole("button", { name: "Elimina definitivamente" }),
      ).not.toBeInTheDocument();
      expect(within(voce).queryByRole("button", { name: "Annulla" })).not.toBeInTheDocument();
      expect(
        within(voce).getByRole("button", { name: `Elimina ${altro.nome}` }),
      ).toBeInTheDocument();
    }
    expect(screen.getAllByRole("button", { name: "Elimina definitivamente" })).toHaveLength(1);
  });

  it("RNF-SIC-07: un nome con HTML viene mostrato come testo e non crea elementi img né attributi onerror", async () => {
    const nomeConHtml = "<img src=x onerror=alert(1)>";
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: {
        stato: 200,
        corpo: [
          {
            id: ID_CON_HTML,
            nome: nomeConHtml,
            url: "https://html.esempio.test/chat",
            ultima_campagna: null,
          },
        ],
      },
    });
    montaApplicazione("/bersagli");

    const link = await screen.findByRole("link", { name: nomeConHtml });
    expect(link).toHaveTextContent(nomeConHtml);
    expect(document.querySelector("img")).toBeNull();
    expect(document.querySelector("[onerror]")).toBeNull();
  });

  it("RF-CMP-09: ogni bersaglio ha il link Storico di NOME verso lo storico delle sue campagne", async () => {
    simulaRete({
      [URL_CORRENTE]: sessioneAttiva,
      [URL_BERSAGLI]: { stato: 200, corpo: [zeta, alfa, media] },
    });
    montaApplicazione("/bersagli");

    await screen.findByRole("list", { name: "I tuoi bersagli" });
    for (const bersaglio of [zeta, alfa, media]) {
      expect(
        within(voceDi(bersaglio.nome)).getByRole("link", { name: `Storico di ${bersaglio.nome}` }),
      ).toHaveAttribute("href", `/bersagli/${bersaglio.id}/campagne`);
    }
  });
});
