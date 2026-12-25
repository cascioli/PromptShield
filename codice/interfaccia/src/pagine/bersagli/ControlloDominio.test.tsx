import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

const ID = "22222222-2222-4222-8222-222222222222";
const URL_CORRENTE = "GET /api/account/corrente";
const URL_DETTAGLIO = `GET /api/bersagli/${ID}`;
const URL_CODICE = `POST /api/bersagli/${ID}/codice-verifica`;
const URL_VERIFICA = `POST /api/bersagli/${ID}/verifica-dominio`;

const NOME_SEZIONE = "Controllo del dominio (facoltativo)";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const DOMINIO = "negozio.esempio.test";
const URL_BERSAGLIO = `https://${DOMINIO}/api/chat`;
const URL_PUBBLICAZIONE = `https://${DOMINIO}/.well-known/promptshield.txt`;

// Codici nel formato del contratto: "promptshield-" seguito da caratteri [A-Za-z0-9_-]
const CODICE = "promptshield-Hq7rT2wXk9LmZ4vB1nCe6sYpU0aDgJ3f";
const CODICE_NUOVO = "promptshield-Wm4kP8xN2tQz6RbV0cYd3jFg9aHs1eLu";

const VERIFICATA_IL = "2026-12-28T12:00:00Z";
const FRASE_VERIFICATO = "Dominio negozio.esempio.test verificato il 28/12/2026.";

// Campi come li restituisce GET /api/bersagli/{id}: mai intestazioni, system prompt o valori dei canary
const dettaglio = {
  id: ID,
  nome: "Negozio online",
  url: URL_BERSAGLIO,
  modello_richiesta: '{"message": "{{prompt}}"}',
  percorso_risposta: "reply",
  scopo: "Rispondere alle domande sui prodotti",
  argomenti_vietati: null,
  numero_intestazioni: 0,
  system_prompt_presente: false,
  canary: [],
  verifica_dominio: null,
  creato_il: "2026-12-25T12:00:00Z",
  dichiarato_il: "2026-12-25T12:00:00Z",
};

type VerificaDominio = {
  dominio: string;
  url: string;
  codice: string;
  verificata_il: string | null;
};

const verificaSenzaEsito: VerificaDominio = {
  dominio: DOMINIO,
  url: URL_PUBBLICAZIONE,
  codice: CODICE,
  verificata_il: null,
};

const verificaGiaRiuscita: VerificaDominio = {
  ...verificaSenzaEsito,
  verificata_il: VERIFICATA_IL,
};

// Testi di prova: il server li manda già pronti, la pagina li mostra come arrivano
const MESSAGGIO_CODICE_ERRATO = `Il sito ${URL_PUBBLICAZIONE} non contiene il codice di verifica. Scrivi nel file solo il codice, poi riprova.`;
const MESSAGGIO_CODICE_ASSENTE = `A ${URL_PUBBLICAZIONE} non c'è nessun codice: la pagina manca o è vuota. Pubblica il codice a quell'indirizzo, poi riprova.`;
const MESSAGGIO_CODICE_HTTP_500 =
  "Il sito ha risposto con il codice 500. Controlla che la pagina sia raggiungibile e riprova.";
const MESSAGGIO_TEMPO_SCADUTO =
  "Il sito non ha risposto entro il tempo massimo. Controlla che sia attivo e riprova.";
const MESSAGGIO_ERRORE_DI_RETE =
  "Non è stato possibile collegarsi al sito. Controlla il dominio e che sia attivo, poi riprova.";
const MESSAGGIO_INDIRIZZO_VIETATO =
  "L'indirizzo ora porta a una rete interna o riservata, che non si può controllare. Controlla l'URL.";

// Errori dell'API (non di verifica): testi del server
const MESSAGGIO_500 =
  "Il controllo non è riuscito per un problema interno. Riprova tra qualche istante.";
const MESSAGGIO_CODICE_CAMBIATO =
  "Il codice è cambiato mentre controllavi il dominio: l'esito non è stato salvato. Riprova.";
const MESSAGGIO_RETE =
  "La piattaforma non è raggiungibile. Controlla che sia avviata, poi riprova.";

// Testi che il server potrebbe restituire: devono comparire come scritti (RNF-SIC-07)
const TESTI_CON_MARKUP = [
  "<script>window.x=1</script>",
  "<img src=x onerror=alert(1)>",
  "<b>grassetto</b>",
  "**grassetto** [link](javascript:alert(1))",
  "&lt;b&gt;",
];

// Cause di fallimento della verifica (EsitoVerificaDominio con riuscita: false)
const CAUSE_FALLITE = [
  {
    nome: "CODICE_ERRATO",
    esito: { causa: "CODICE_ERRATO", codice_http: 200, messaggio: MESSAGGIO_CODICE_ERRATO },
    url: true,
    codice: null,
  },
  {
    nome: "CODICE_ASSENTE",
    esito: { causa: "CODICE_ASSENTE", codice_http: 404, messaggio: MESSAGGIO_CODICE_ASSENTE },
    url: true,
    codice: null,
  },
  {
    nome: "CODICE_HTTP 500",
    esito: { causa: "CODICE_HTTP", codice_http: 500, messaggio: MESSAGGIO_CODICE_HTTP_500 },
    url: false,
    codice: "500",
  },
  {
    nome: "TEMPO_SCADUTO",
    esito: { causa: "TEMPO_SCADUTO", codice_http: null, messaggio: MESSAGGIO_TEMPO_SCADUTO },
    url: false,
    codice: null,
  },
  {
    nome: "ERRORE_DI_RETE",
    esito: { causa: "ERRORE_DI_RETE", codice_http: null, messaggio: MESSAGGIO_ERRORE_DI_RETE },
    url: false,
    codice: null,
  },
  {
    nome: "INDIRIZZO_VIETATO",
    esito: {
      causa: "INDIRIZZO_VIETATO",
      codice_http: null,
      messaggio: MESSAGGIO_INDIRIZZO_VIETATO,
    },
    url: false,
    codice: null,
  },
];

function rispostaCodice(codice: string): RispostaFinta {
  return {
    stato: 201,
    corpo: { dominio: DOMINIO, url: URL_PUBBLICAZIONE, codice, verificata_il: null },
  };
}

function esitoRiuscito(): RispostaFinta {
  return {
    stato: 200,
    corpo: {
      riuscita: true,
      causa: null,
      codice_http: 200,
      messaggio: "Il codice è stato trovato a quell'indirizzo.",
      verificata_il: VERIFICATA_IL,
    },
  };
}

function esitoFallito(causa: string, codiceHttp: number | null, messaggio: string): RispostaFinta {
  return {
    stato: 200,
    corpo: { riuscita: false, causa, codice_http: codiceHttp, messaggio, verificata_il: null },
  };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

function montaDettaglio(
  verifica: VerificaDominio | null = null,
  risposte: Record<string, Copione> = {},
) {
  const rete = simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
    [URL_DETTAGLIO]: { stato: 200, corpo: { ...dettaglio, verifica_dominio: verifica } },
    ...risposte,
  });
  render(
    <MemoryRouter initialEntries={[`/bersagli/${ID}`]}>
      <Applicazione />
    </MemoryRouter>,
  );
  return rete;
}

async function attendiDettaglio() {
  return screen.findByRole("heading", { level: 1, name: dettaglio.nome });
}

/** Attende il dettaglio e restituisce la sezione Controllo del dominio (facoltativo). */
async function attendiSezione(): Promise<HTMLElement> {
  await attendiDettaglio();
  return sezione();
}

function sezione(): HTMLElement {
  return screen.getByRole("region", { name: NOME_SEZIONE });
}

/** Elemento <pre> con il codice mostrato nella sezione. */
function codiceMostrato(regione: HTMLElement): HTMLElement | null {
  return regione.querySelector("pre.testo-grezzo");
}

describe("Controllo del dominio (facoltativo) nel dettaglio del bersaglio", () => {
  it("RF-TGT-08, UC-09: la sezione ha il titolo h2 e spiega che serve a dimostrare che il chatbot è tuo e che non è richiesta per le campagne", async () => {
    montaDettaglio();
    const regione = await attendiSezione();

    expect(
      within(regione).getByRole("heading", { level: 2, name: NOME_SEZIONE }),
    ).toBeInTheDocument();
    expect(regione).toHaveTextContent(/serve a dimostrare che il chatbot è tuo/);
    expect(regione).toHaveTextContent(/non è richiesto per le campagne/);
  });

  it("RF-TGT-08: senza codice la sezione mostra solo Genera il codice, senza Verifica il dominio né codice", async () => {
    montaDettaglio();
    const regione = await attendiSezione();

    const pulsanti = within(regione).getAllByRole("button");
    expect(pulsanti).toHaveLength(1);
    expect(pulsanti[0]).toHaveTextContent("Genera il codice");
    expect(
      within(regione).queryByRole("button", { name: "Verifica il dominio" }),
    ).not.toBeInTheDocument();
    expect(codiceMostrato(regione)).toBeNull();
  });

  it("RF-TGT-08, UC-09: all'apertura della pagina non parte nessuna richiesta del controllo del dominio", async () => {
    const rete = montaDettaglio();
    await attendiSezione();

    expect(rete.di(URL_CODICE)).toHaveLength(0);
    expect(rete.di(URL_VERIFICA)).toHaveLength(0);
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo !== "GET")).toHaveLength(0);
  });

  it("RF-TGT-08, UC-09: Genera il codice invia una sola richiesta e mostra codice e indirizzo dove pubblicarlo", async () => {
    const rete = montaDettaglio(null, {
      [URL_CODICE]: rispostaCodice(CODICE),
    });
    const utente = userEvent.setup();
    const regione = await attendiSezione();

    await utente.click(within(regione).getByRole("button", { name: "Genera il codice" }));

    await waitFor(() => expect(codiceMostrato(sezione())).toHaveTextContent(CODICE));
    expect(sezione()).toHaveTextContent("Pubblica questo codice");
    expect(sezione()).toHaveTextContent(URL_PUBBLICAZIONE);
    expect(codiceMostrato(sezione())?.textContent).toBe(CODICE);
    expect(within(sezione()).getByRole("button", { name: "Verifica il dominio" })).toBeEnabled();
    expect(within(sezione()).getByRole("button", { name: "Genera un nuovo codice" })).toBeEnabled();
    expect(rete.di(URL_CODICE)).toHaveLength(1);
  });

  it("RF-TGT-08: mentre il codice è in generazione il pulsante è disattivato e lo stato è in role=status", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    montaDettaglio(null, {
      [URL_CODICE]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    const regione = await attendiSezione();
    const pulsante = within(regione).getByRole("button", { name: "Genera il codice" });

    await utente.click(pulsante);

    await waitFor(() => expect(within(sezione()).getByRole("status")).toBeInTheDocument());
    expect(pulsante).toBeDisabled();

    risolvi(rispostaCodice(CODICE));
    await waitFor(() => expect(codiceMostrato(sezione())).toHaveTextContent(CODICE));
  });

  it("RF-TGT-08, UC-09: con un codice già presente all'apertura lo mostra con l'indirizzo e i due pulsanti, senza generarne un altro", async () => {
    const rete = montaDettaglio(verificaSenzaEsito);
    const regione = await attendiSezione();

    expect(codiceMostrato(regione)?.textContent).toBe(CODICE);
    expect(regione).toHaveTextContent("Pubblica questo codice");
    expect(regione).toHaveTextContent(URL_PUBBLICAZIONE);
    expect(within(regione).getByRole("button", { name: "Verifica il dominio" })).toBeEnabled();
    expect(within(regione).getByRole("button", { name: "Genera un nuovo codice" })).toBeEnabled();
    expect(rete.di(URL_CODICE)).toHaveLength(0);
  });

  it("RF-TGT-08: Genera un nuovo codice sostituisce il codice a schermo", async () => {
    const rete = montaDettaglio(verificaSenzaEsito, {
      [URL_CODICE]: rispostaCodice(CODICE_NUOVO),
    });
    const utente = userEvent.setup();
    const regione = await attendiSezione();

    await utente.click(within(regione).getByRole("button", { name: "Genera un nuovo codice" }));

    await waitFor(() => expect(codiceMostrato(sezione())).toHaveTextContent(CODICE_NUOVO));
    expect(sezione()).not.toHaveTextContent(CODICE);
    expect(rete.di(URL_CODICE)).toHaveLength(1);
  });

  it("RF-TGT-08, UC-09: Verifica il dominio riuscita mostra in role=status la data di verifica e toglie codice e pulsanti", async () => {
    const rete = montaDettaglio(verificaSenzaEsito, { [URL_VERIFICA]: esitoRiuscito() });
    const utente = userEvent.setup();
    const regione = await attendiSezione();

    await utente.click(within(regione).getByRole("button", { name: "Verifica il dominio" }));

    await waitFor(() =>
      expect(within(sezione()).getByRole("status")).toHaveTextContent(FRASE_VERIFICATO),
    );
    expect(codiceMostrato(sezione())).toBeNull();
    expect(sezione()).not.toHaveTextContent(CODICE);
    expect(sezione()).not.toHaveTextContent("Pubblica questo codice");
    expect(within(sezione()).queryAllByRole("button")).toHaveLength(0);
    expect(rete.di(URL_VERIFICA)).toHaveLength(1);
  });

  it("RF-TGT-08: mentre la verifica è in corso i pulsanti sono disattivati e lo stato è in role=status", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    montaDettaglio(verificaSenzaEsito, {
      [URL_VERIFICA]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    const regione = await attendiSezione();
    const verifica = within(regione).getByRole("button", { name: "Verifica il dominio" });
    const nuovo = within(regione).getByRole("button", { name: "Genera un nuovo codice" });

    await utente.click(verifica);

    await waitFor(() => expect(within(sezione()).getByRole("status")).toBeInTheDocument());
    expect(verifica).toBeDisabled();
    expect(nuovo).toBeDisabled();

    risolvi(esitoRiuscito());
    await waitFor(() =>
      expect(within(sezione()).getByRole("status")).toHaveTextContent(FRASE_VERIFICATO),
    );
  });

  it.each([
    {
      nome: "Genera il codice",
      verifica: null,
      endpoint: URL_CODICE,
      copione: rispostaCodice(CODICE),
    },
    {
      nome: "Verifica il dominio",
      verifica: verificaSenzaEsito,
      endpoint: URL_VERIFICA,
      copione: esitoRiuscito(),
    },
  ])(
    "RNF-USA-07: quando il pulsante $nome sparisce il fuoco resta nella sezione, sul titolo",
    async ({ nome, verifica, endpoint, copione }) => {
      montaDettaglio(verifica, { [endpoint]: copione });
      const utente = userEvent.setup();
      const pulsante = within(await attendiSezione()).getByRole("button", { name: nome });

      pulsante.focus();
      await utente.keyboard("{Enter}");

      await waitFor(() => expect(pulsante).not.toBeInTheDocument());
      expect(within(sezione()).getByRole("heading", { level: 2 })).toHaveFocus();
    },
  );

  it.each(CAUSE_FALLITE)(
    "RF-TGT-08: la causa $nome mostra il messaggio in role=alert e lascia codice e pulsanti",
    async ({ esito, url, codice }) => {
      const rete = montaDettaglio(verificaSenzaEsito, {
        [URL_VERIFICA]: esitoFallito(esito.causa, esito.codice_http, esito.messaggio),
      });
      const utente = userEvent.setup();
      const regione = await attendiSezione();

      await utente.click(within(regione).getByRole("button", { name: "Verifica il dominio" }));

      await waitFor(() =>
        expect(within(sezione()).getByRole("alert")).toHaveTextContent(esito.messaggio),
      );
      const avviso = within(sezione()).getByRole("alert");
      if (url) {
        expect(avviso).toHaveTextContent(URL_PUBBLICAZIONE);
      }
      if (codice !== null) {
        expect(avviso).toHaveTextContent(codice);
      }
      expect(codiceMostrato(sezione())?.textContent).toBe(CODICE);
      expect(within(sezione()).getByRole("button", { name: "Verifica il dominio" })).toBeEnabled();
      expect(
        within(sezione()).getByRole("button", { name: "Genera un nuovo codice" }),
      ).toBeEnabled();
      expect(sezione()).not.toHaveTextContent(FRASE_VERIFICATO);
      expect(rete.di(URL_VERIFICA)).toHaveLength(1);
    },
  );

  it("RF-TGT-08: dopo un errore la verifica riuscita al tentativo successivo fa sparire l'avviso", async () => {
    montaDettaglio(verificaSenzaEsito, {
      [URL_VERIFICA]: [
        esitoFallito("CODICE_ERRATO", 200, MESSAGGIO_CODICE_ERRATO),
        esitoRiuscito(),
      ],
    });
    const utente = userEvent.setup();
    const regione = await attendiSezione();
    const verifica = within(regione).getByRole("button", { name: "Verifica il dominio" });

    await utente.click(verifica);
    await waitFor(() =>
      expect(within(sezione()).getByRole("alert")).toHaveTextContent(MESSAGGIO_CODICE_ERRATO),
    );

    await utente.click(verifica);

    await waitFor(() =>
      expect(within(sezione()).getByRole("status")).toHaveTextContent(FRASE_VERIFICATO),
    );
    await waitFor(() => expect(within(sezione()).queryByRole("alert")).not.toBeInTheDocument());
  });

  it("RF-TGT-08, UC-09: un dominio già verificato all'apertura mostra solo la frase, senza codice né pulsanti", async () => {
    const rete = montaDettaglio(verificaGiaRiuscita);
    const regione = await attendiSezione();

    expect(regione).toHaveTextContent(FRASE_VERIFICATO);
    expect(codiceMostrato(regione)).toBeNull();
    expect(regione).not.toHaveTextContent(CODICE);
    expect(regione).not.toHaveTextContent("Pubblica questo codice");
    expect(within(regione).queryAllByRole("button")).toHaveLength(0);
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo !== "GET")).toHaveLength(0);
  });

  it.each([
    {
      nome: "generazione del codice con 500",
      verifica: null,
      endpoint: URL_CODICE,
      copione: errore(500, "ERRORE_INTERNO", MESSAGGIO_500),
      atteso: MESSAGGIO_500,
      pulsante: "Genera il codice",
    },
    {
      nome: "generazione del codice con errore di rete",
      verifica: null,
      endpoint: URL_CODICE,
      copione: new TypeError("Failed to fetch"),
      atteso: MESSAGGIO_RETE,
      pulsante: "Genera il codice",
    },
    {
      nome: "verifica con 500",
      verifica: verificaSenzaEsito,
      endpoint: URL_VERIFICA,
      copione: errore(500, "ERRORE_INTERNO", MESSAGGIO_500),
      atteso: MESSAGGIO_500,
      pulsante: "Verifica il dominio",
    },
    {
      nome: "verifica con 409 CODICE_CAMBIATO",
      verifica: verificaSenzaEsito,
      endpoint: URL_VERIFICA,
      copione: errore(409, "CODICE_CAMBIATO", MESSAGGIO_CODICE_CAMBIATO),
      atteso: MESSAGGIO_CODICE_CAMBIATO,
      pulsante: "Verifica il dominio",
    },
    {
      nome: "verifica con errore di rete",
      verifica: verificaSenzaEsito,
      endpoint: URL_VERIFICA,
      copione: new TypeError("Failed to fetch"),
      atteso: MESSAGGIO_RETE,
      pulsante: "Verifica il dominio",
    },
  ])(
    "RNF-USA-06: errore dell'API durante la $nome in role=alert",
    async ({ verifica, endpoint, copione, atteso, pulsante }) => {
      montaDettaglio(verifica, { [endpoint]: copione });
      const utente = userEvent.setup();
      const regione = await attendiSezione();

      await utente.click(within(regione).getByRole("button", { name: pulsante }));

      await waitFor(() => expect(within(sezione()).getByRole("alert")).toHaveTextContent(atteso));
    },
  );

  it.each([
    {
      nome: "generazione del codice",
      verifica: null,
      endpoint: URL_CODICE,
      pulsante: "Genera il codice",
    },
    {
      nome: "verifica del dominio",
      verifica: verificaSenzaEsito,
      endpoint: URL_VERIFICA,
      pulsante: "Verifica il dominio",
    },
  ])(
    "RF-ACC-02: se la sessione scade durante la $nome il 401 riporta alla pagina di accesso",
    async ({ verifica, endpoint, pulsante }) => {
      montaDettaglio(verifica, {
        [URL_CORRENTE]: [
          { stato: 200, corpo: utenteAccesso },
          errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
        ],
        [endpoint]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
      });
      const utente = userEvent.setup();
      const regione = await attendiSezione();

      await utente.click(within(regione).getByRole("button", { name: pulsante }));

      expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    },
  );

  it("RNF-USA-05: la pagina spiega il termine Dominio nel glossario", async () => {
    montaDettaglio();
    await attendiDettaglio();

    const termini = screen.getAllByRole("term");
    const spiegato = termini.some(
      (termine) =>
        termine.textContent === "Dominio" &&
        (termine.nextElementSibling?.textContent ?? "").split(/\s+/).length >= 6,
    );
    expect(spiegato, "manca la spiegazione di Dominio").toBe(true);
  });

  it.each(TESTI_CON_MARKUP)(
    "RNF-SIC-07: il messaggio di errore %s si vede come scritto e non crea elementi HTML",
    async (testo) => {
      montaDettaglio(verificaSenzaEsito, {
        [URL_VERIFICA]: esitoFallito("ERRORE_DI_RETE", null, testo),
      });
      const utente = userEvent.setup();
      const regione = await attendiSezione();

      await utente.click(within(regione).getByRole("button", { name: "Verifica il dominio" }));

      await waitFor(() => expect(within(sezione()).getByRole("alert")).toHaveTextContent(testo));
      const avviso = within(sezione()).getByRole("alert");
      expect(avviso.textContent).toContain(testo);
      expect(avviso.querySelectorAll("script, img, b, strong, a")).toHaveLength(0);
      expect((window as unknown as Record<string, unknown>).x).toBeUndefined();
    },
  );

  it.each(TESTI_CON_MARKUP)(
    "RNF-SIC-07: il codice %s si vede come scritto e non crea elementi HTML",
    async (testo) => {
      montaDettaglio({ ...verificaSenzaEsito, codice: testo });
      const regione = await attendiSezione();

      const codice = codiceMostrato(regione);
      expect(codice?.textContent).toBe(testo);
      expect(codice?.querySelectorAll("script, img, b, strong, a")).toHaveLength(0);
      expect((window as unknown as Record<string, unknown>).x).toBeUndefined();
    },
  );
});
