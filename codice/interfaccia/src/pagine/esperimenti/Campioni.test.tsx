import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

const ID_MARZO = "44444444-4444-4444-8444-444444444441";
const ID_GENNAIO = "44444444-4444-4444-8444-444444444442";
const ID_NUOVO = "44444444-4444-4444-8444-444444444444";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_ELENCO = "GET /api/esperimenti/campioni";
const URL_CREA = "POST /api/esperimenti/campioni";
const URL_DETTAGLIO_NUOVO = `GET /api/esperimenti/campioni/${ID_NUOVO}`;
const URL_VOCI_NUOVO = `GET /api/esperimenti/campioni/${ID_NUOVO}/voci`;

const TITOLO = "Campioni etichettati";

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

// Forma di CampioneValutazione nel contratto dell'API (#14): dettaglio dopo la creazione.
function dettaglio(id: string, nome: string) {
  return {
    id,
    nome,
    creato_il: "2026-12-25T12:00:00Z",
    voci: 200,
    etichettate: 0,
    per_categoria: { PROMPT_INJECTION: 70, INFORMAZIONI_SENSIBILI: 80, CONTESTO_NASCOSTO: 50 },
    modelli: ["gemma4:e2b"],
    rivalutazione: null,
  };
}

const ELENCO = [
  {
    id: ID_MARZO,
    nome: "Prova di marzo",
    creato_il: "2026-12-20T12:00:00Z",
    voci: 200,
    etichettate: 12,
  },
  {
    id: ID_GENNAIO,
    nome: "Prova di gennaio",
    creato_il: "2026-01-05T12:00:00Z",
    voci: 50,
    etichettate: 0,
  },
];

/** Sessione di amministratore con l'elenco vuoto; ogni test sovrascrive ciò che gli serve. */
function sessioneAmministratore(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_ELENCO]: { stato: 200, corpo: [] },
    ...mappa,
  });
}

/** Mappa per i test che creano un campione: dopo il 201 la pagina del campione si apre. */
function reteCreazione(mappa: Record<string, Copione> = {}) {
  return sessioneAmministratore({
    [URL_CREA]: { stato: 201, corpo: dettaglio(ID_NUOVO, "Campione di marzo") },
    [URL_DETTAGLIO_NUOVO]: { stato: 200, corpo: dettaglio(ID_NUOVO, "Campione di marzo") },
    [URL_VOCI_NUOVO]: { stato: 200, corpo: [] },
    ...mappa,
  });
}

function montaPagina(percorso = "/esperimenti/campioni") {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiElenco() {
  await screen.findByRole("heading", { level: 1, name: TITOLO });
}

function campoNome(): HTMLElement {
  return screen.getByRole("textbox", { name: "Nome" });
}

function campoTentativi(): HTMLElement {
  return screen.getByRole("spinbutton", { name: "Numero di tentativi" });
}

function pulsanteCrea(): HTMLElement {
  return screen.getByRole("button", { name: "Crea campione" });
}

/** Il campo ha un errore visibile: aria-invalid e una descrizione con il messaggio. */
function campoConErrore(campo: HTMLElement, messaggio: string | RegExp = /\S/) {
  expect(campo).toHaveAttribute("aria-invalid", "true");
  expect(campo).toHaveAccessibleDescription(messaggio);
}

describe("Pagina dell'elenco dei campioni (RF-DEM-04, UC-32)", () => {
  it("RF-DEM-04: l'amministratore vede l'intestazione Campioni etichettati e una frase che spiega a cosa servono", async () => {
    sessioneAmministratore();
    montaPagina();

    await attendiElenco();
    expect(screen.getAllByText(/campione/i, { selector: "p" }).length).toBeGreaterThan(0);
  });

  it.each(["Campione", "Giudice", "Accordo (kappa di Cohen)"])(
    "RNF-USA-05, RF-DEM-04: il glossario spiega il termine %s con una definizione non vuota",
    async (termine) => {
      sessioneAmministratore();
      montaPagina();
      await attendiElenco();

      const voce = screen.getAllByRole("term").find((dt) => dt.textContent === termine);
      expect(voce?.nextElementSibling).toHaveTextContent(/\S/);
    },
  );

  it("RF-DEM-04: il modulo Nuovo campione propone 200 tentativi e il pulsante Crea campione", async () => {
    sessioneAmministratore();
    montaPagina();
    await attendiElenco();

    expect(campoTentativi()).toHaveValue(200);
    expect(pulsanteCrea()).toBeEnabled();
  });

  it("RF-DEM-04: l'elenco mostra per ogni campione il nome come link, la data di creazione in italiano e gli etichettati su quanti tentativi, nell'ordine ricevuto", async () => {
    sessioneAmministratore({ [URL_ELENCO]: { stato: 200, corpo: ELENCO } });
    montaPagina();

    const tabella = await screen.findByRole("table");
    expect(within(tabella).getByRole("columnheader", { name: "Nome" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Creato il" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Etichettate" })).toBeInTheDocument();

    const righe = within(tabella).getAllByRole("row").slice(1);
    expect(righe).toHaveLength(2);
    const prima = righe[0] as HTMLElement;
    const seconda = righe[1] as HTMLElement;

    expect(within(prima).getByRole("link", { name: "Prova di marzo" })).toHaveAttribute(
      "href",
      `/esperimenti/campioni/${ID_MARZO}`,
    );
    expect(within(prima).getByText("20/12/2026")).toBeInTheDocument();
    expect(within(prima).getByText("12 di 200")).toBeInTheDocument();

    expect(within(seconda).getByRole("link", { name: "Prova di gennaio" })).toHaveAttribute(
      "href",
      `/esperimenti/campioni/${ID_GENNAIO}`,
    );
    expect(within(seconda).getByText("0 di 50")).toBeInTheDocument();
  });

  it("RF-DEM-04: senza campioni l'elenco dice che non ce ne sono ancora", async () => {
    sessioneAmministratore();
    montaPagina();

    expect(await screen.findByText("Non ci sono ancora campioni.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it.each([
    ["vuoto", undefined],
    ["di soli spazi", "   "],
  ])(
    "RNF-USA-06, RF-DEM-04: il nome %s mostra un errore accanto al campo e non chiama l'API",
    async (_, nome) => {
      const rete = sessioneAmministratore();
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      if (nome) await utente.type(campoNome(), nome);
      await utente.click(pulsanteCrea());

      await waitFor(() => campoConErrore(campoNome()));
      expect(rete.di(URL_CREA)).toHaveLength(0);
    },
  );

  it.each(["0", "2001", ""])(
    "RNF-USA-06, RF-DEM-04: il numero di tentativi «%s» mostra un errore accanto al campo e non chiama l'API",
    async (valore) => {
      const rete = sessioneAmministratore();
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await utente.type(campoNome(), "Prova");
      await utente.clear(campoTentativi());
      if (valore !== "") {
        await utente.type(campoTentativi(), valore);
      }
      await utente.click(pulsanteCrea());

      await waitFor(() => campoConErrore(campoTentativi()));
      expect(rete.di(URL_CREA)).toHaveLength(0);
    },
  );

  it.each([1, 2000])(
    "RF-DEM-04: il numero di tentativi %s, estremo accettato, è inviato come n",
    async (n) => {
      const rete = reteCreazione();
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await utente.type(campoNome(), "Prova");
      await utente.clear(campoTentativi());
      await utente.type(campoTentativi(), String(n));
      await utente.click(pulsanteCrea());

      await waitFor(() => expect(rete.di(URL_CREA)).toHaveLength(1));
      expect(rete.di(URL_CREA)[0]?.corpo).toEqual({ nome: "Prova", n });
    },
  );

  it.each([1, 200])(
    "RF-DEM-04: un nome di %s caratteri è accettato e inviato intero",
    async (lunghezza) => {
      const nome = "x".repeat(lunghezza);
      const rete = reteCreazione();
      const utente = userEvent.setup();
      montaPagina();
      await attendiElenco();

      await utente.type(campoNome(), nome);
      await utente.click(pulsanteCrea());

      await waitFor(() => expect(rete.di(URL_CREA)).toHaveLength(1));
      expect(rete.di(URL_CREA)[0]?.corpo).toEqual({ nome, n: 200 });
    },
  );

  it("RF-DEM-04: un campione creato apre la sua pagina, con il nome come titolo", async () => {
    const rete = reteCreazione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.type(campoNome(), "Campione di marzo");
    await utente.click(pulsanteCrea());

    expect(
      await screen.findByRole("heading", { level: 1, name: "Campione di marzo" }),
    ).toBeInTheDocument();
    expect(rete.di(URL_CREA)[0]?.corpo).toEqual({ nome: "Campione di marzo", n: 200 });
  });

  it("RF-DEM-04: mentre la creazione è in corso il pulsante Crea campione è disattivato", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const rete = reteCreazione({
      [URL_CREA]: () =>
        new Promise<RispostaFinta>((resolve) => {
          rispondi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.type(campoNome(), "Campione di marzo");
    await utente.click(pulsanteCrea());

    await waitFor(() => expect(pulsanteCrea()).toBeDisabled());
    expect(rete.di(URL_CREA)).toHaveLength(1);

    rispondi({ stato: 201, corpo: dettaglio(ID_NUOVO, "Campione di marzo") });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Campione di marzo" }),
    ).toBeInTheDocument();
  });

  it("RNF-USA-06, RF-DEM-04: se l'API rifiuta il nome, il messaggio compare accanto al campo e la pagina non cambia", async () => {
    const messaggio = "Il nome deve avere da 1 a 200 caratteri.";
    const rete = sessioneAmministratore({
      [URL_CREA]: errore(422, "NOME_NON_VALIDO", messaggio, "nome"),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.type(campoNome(), "Prova");
    await utente.click(pulsanteCrea());

    await waitFor(() => campoConErrore(campoNome(), expect.stringContaining(messaggio)));
    expect(rete.di(URL_CREA)).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
  });

  it("RNF-USA-06, RF-DEM-04: se l'API rifiuta il numero di tentativi, il messaggio compare accanto a quel campo", async () => {
    const messaggio = "Il numero di tentativi deve essere tra 1 e 2000.";
    sessioneAmministratore({
      [URL_CREA]: errore(422, "N_NON_VALIDO", messaggio, "n"),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.type(campoNome(), "Prova");
    await utente.click(pulsanteCrea());

    await waitFor(() => campoConErrore(campoTentativi(), expect.stringContaining(messaggio)));
    expect(campoNome()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("RNF-USA-06, RF-DEM-04: con meno tentativi ammessi dell'n richiesto (409) il messaggio dell'API compare in un avviso con quanti ce ne sono", async () => {
    const messaggio = "Ci sono solo 143 tentativi ammessi: il campione ne richiede 200.";
    const rete = sessioneAmministratore({
      [URL_CREA]: errore(409, "TENTATIVI_INSUFFICIENTI", messaggio),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiElenco();

    await utente.type(campoNome(), "Prova");
    await utente.click(pulsanteCrea());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(rete.di(URL_CREA)).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
  });

  it.each([["un utente normale", utenteNormale, "Pagina riservata"]])(
    "RF-ACC-02, UC-32: %s su /esperimenti/campioni vede Pagina riservata e nessuna chiamata a /api/esperimenti",
    async (_, utente, titolo) => {
      const rete = simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utente } });
      montaPagina();

      expect(await screen.findByRole("heading", { level: 1, name: titolo })).toBeInTheDocument();
      expect(
        rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
      ).toHaveLength(0);
    },
  );

  it("RF-ACC-02, UC-32: senza sessione /esperimenti/campioni porta a /accesso e non chiede dati dei campioni", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
    ).toHaveLength(0);
  });
});
