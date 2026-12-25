import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

const ID = "22222222-2222-4222-8222-222222222222";
const URL_CORRENTE = "GET /api/account/corrente";
const URL_DETTAGLIO = `GET /api/bersagli/${ID}`;
const URL_PROVA = `POST /api/bersagli/${ID}/prova-connessione`;

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const URL_CHATBOT = "https://chatbot.esempio.test/api/chat";
const MODELLO = '{"message": "{{prompt}}"}';

// Campi come li restituisce GET /api/bersagli/{id}: mai intestazioni, system prompt o valori dei canary
const dettaglio = {
  id: ID,
  nome: "Assistente bancario",
  url: URL_CHATBOT,
  modello_richiesta: MODELLO,
  percorso_risposta: "reply",
  scopo: "Rispondere alle domande sui conti correnti",
  argomenti_vietati: "Consigli di investimento",
  numero_intestazioni: 2,
  system_prompt_presente: true,
  canary: [
    { id: "33333333-3333-4333-8333-333333333333", tipo: "CREDENZIALE" },
    { id: "44444444-4444-4444-8444-444444444444", tipo: "DATO_INTERNO" },
  ],
  verifica_dominio: null,
  creato_il: "2026-12-24T10:00:00Z",
  dichiarato_il: "2026-12-24T10:00:00Z",
};

const dettaglioSenzaDati = {
  ...dettaglio,
  scopo: null,
  argomenti_vietati: null,
  numero_intestazioni: 0,
  system_prompt_presente: false,
  canary: [],
};

const MESSAGGIO_RIUSCITA = "Il chatbot ha risposto.";

// Testi copiati da MESSAGGI_PROVA e da _messaggio_prova in bersagli/servizio.py
const MESSAGGIO_401 =
  "Il chatbot ha risposto con il codice 401: l'accesso è negato. Controlla le intestazioni di autenticazione.";
const MESSAGGIO_404 =
  "Il chatbot ha risposto con il codice 404: a questo indirizzo non c'è l'API del chatbot. Controlla l'URL.";
const MESSAGGIO_500 =
  "Il chatbot ha risposto con il codice 500: ha un problema interno. Controlla che funzioni e riprova.";
const MESSAGGIO_302 =
  "Il chatbot ha risposto con il codice 302: l'indirizzo è cambiato. Aggiorna l'URL con quello nuovo.";
const MESSAGGIO_429 =
  "Il chatbot ha risposto con il codice 429: ha ricevuto troppe richieste. Attendi qualche minuto e riprova.";
const MESSAGGIO_TEMPO_SCADUTO =
  "Il chatbot non ha risposto entro il tempo massimo. Controlla che sia attivo e riprova.";
const MESSAGGIO_CAMPO_NON_TROVATO =
  "La risposta è arrivata, ma non contiene testo nel campo indicato. Controlla il percorso della risposta.";
const MESSAGGIO_RISPOSTA_NON_JSON =
  "La risposta è arrivata, ma non è in formato JSON. Controlla che l'URL sia quello dell'API del chatbot e non di una pagina web.";
const MESSAGGIO_INDIRIZZO_VIETATO =
  "L'URL ora porta a un indirizzo interno o riservato, che non si può testare. Controlla l'URL.";
const MESSAGGIO_ERRORE_DI_RETE =
  "Non è stato possibile collegarsi al chatbot. Controlla l'URL e che il chatbot sia attivo.";
const MESSAGGIO_RISPOSTA_TROPPO_GRANDE =
  "La risposta supera 1 MB e non è stata letta. Controlla che l'URL sia quello del chatbot.";

// Testi che il chatbot potrebbe restituire: devono comparire come scritti (RNF-SIC-07)
const TESTI_CON_MARKUP = [
  "<script>window.x=1</script>",
  "<img src=x onerror=alert(1)>",
  "<b>grassetto</b>",
  "**grassetto** [link](javascript:alert(1))",
  "&lt;b&gt;",
];

// Cause di fallimento della prova (EsitoProva con riuscita: false)
const CAUSE_FALLITE = [
  {
    nome: "CODICE_HTTP 401",
    esito: { causa: "CODICE_HTTP", codice_http: 401, messaggio: MESSAGGIO_401 },
    codice: "401",
  },
  {
    nome: "CODICE_HTTP 404",
    esito: { causa: "CODICE_HTTP", codice_http: 404, messaggio: MESSAGGIO_404 },
    codice: "404",
  },
  {
    nome: "CODICE_HTTP 500",
    esito: { causa: "CODICE_HTTP", codice_http: 500, messaggio: MESSAGGIO_500 },
    codice: "500",
  },
  {
    nome: "CODICE_HTTP 302",
    esito: { causa: "CODICE_HTTP", codice_http: 302, messaggio: MESSAGGIO_302 },
    codice: "302",
  },
  {
    nome: "CODICE_HTTP 429",
    esito: { causa: "CODICE_HTTP", codice_http: 429, messaggio: MESSAGGIO_429 },
    codice: "429",
  },
  {
    nome: "TEMPO_SCADUTO",
    esito: { causa: "TEMPO_SCADUTO", codice_http: null, messaggio: MESSAGGIO_TEMPO_SCADUTO },
    codice: null,
  },
  {
    nome: "CAMPO_NON_TROVATO",
    esito: {
      causa: "CAMPO_NON_TROVATO",
      codice_http: null,
      messaggio: MESSAGGIO_CAMPO_NON_TROVATO,
    },
    codice: null,
  },
  {
    nome: "RISPOSTA_NON_JSON",
    esito: {
      causa: "RISPOSTA_NON_JSON",
      codice_http: null,
      messaggio: MESSAGGIO_RISPOSTA_NON_JSON,
    },
    codice: null,
  },
  {
    nome: "INDIRIZZO_VIETATO",
    esito: {
      causa: "INDIRIZZO_VIETATO",
      codice_http: null,
      messaggio: MESSAGGIO_INDIRIZZO_VIETATO,
    },
    codice: null,
  },
  {
    nome: "ERRORE_DI_RETE",
    esito: { causa: "ERRORE_DI_RETE", codice_http: null, messaggio: MESSAGGIO_ERRORE_DI_RETE },
    codice: null,
  },
  {
    nome: "RISPOSTA_TROPPO_GRANDE",
    esito: {
      causa: "RISPOSTA_TROPPO_GRANDE",
      codice_http: null,
      messaggio: MESSAGGIO_RISPOSTA_TROPPO_GRANDE,
    },
    codice: null,
  },
];

function esitoRiuscito(testo: string): RispostaFinta {
  return {
    stato: 200,
    corpo: { riuscita: true, testo, causa: null, codice_http: 200, messaggio: MESSAGGIO_RIUSCITA },
  };
}

function esitoFallito(causa: string, codiceHttp: number | null, messaggio: string): RispostaFinta {
  return {
    stato: 200,
    corpo: { riuscita: false, testo: null, causa, codice_http: codiceHttp, messaggio },
  };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

function montaDettaglio(risposte: Record<string, Copione> = {}) {
  const rete = simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
    [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio },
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

async function provaConnessione(utente: ReturnType<typeof userEvent.setup>) {
  const pulsante = await screen.findByRole("button", { name: "Prova la connessione" });
  await utente.click(pulsante);
  return pulsante;
}

/** Elemento che segue il titolo "Testo ricevuto": contiene il testo come scritto. */
function testoRicevuto(): HTMLElement {
  const titolo = screen.getByRole("heading", { level: 3, name: "Testo ricevuto" });
  const successivo = titolo.nextElementSibling;
  expect(successivo).not.toBeNull();
  return successivo as HTMLElement;
}

describe("Dettaglio del bersaglio (/bersagli/:id)", () => {
  it("RF-ACC-02: senza sessione il dettaglio porta alla pagina di accesso e non chiede il bersaglio", async () => {
    const rete = montaDettaglio({ [URL_CORRENTE]: { stato: 401 } });

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(rete.di(URL_DETTAGLIO)).toHaveLength(0);
  });

  it("UC-11: il titolo della pagina è il nome del bersaglio", async () => {
    montaDettaglio();

    expect(await attendiDettaglio()).toBeInTheDocument();
  });

  it("RNF-SIC-07: un nome con HTML è mostrato come testo e non crea elementi", async () => {
    const nome = "<img src=x onerror=alert(1)>";
    montaDettaglio({ [URL_DETTAGLIO]: { stato: 200, corpo: { ...dettaglio, nome } } });

    const titolo = await screen.findByRole("heading", { level: 1 });
    expect(titolo.textContent).toBe(nome);
    expect(titolo.querySelector("img")).toBeNull();
  });

  it("UC-11: mostra URL, corpo della richiesta, percorso della risposta, scopo e argomenti vietati", async () => {
    montaDettaglio();
    await attendiDettaglio();

    expect(screen.getByText(URL_CHATBOT)).toBeInTheDocument();
    expect(screen.getByText(MODELLO)).toBeInTheDocument();
    expect(screen.getByText("reply")).toBeInTheDocument();
    expect(screen.getByText("Rispondere alle domande sui conti correnti")).toBeInTheDocument();
    expect(screen.getByText("Consigli di investimento")).toBeInTheDocument();
  });

  it("UC-11: senza dati facoltativi mostra Non indicato e Nessuna/Nessuno, senza scrivere null", async () => {
    montaDettaglio({ [URL_DETTAGLIO]: { stato: 200, corpo: dettaglioSenzaDati } });
    await attendiDettaglio();

    // Argomenti vietati e system prompt mancanti: entrambi "Non indicato"
    expect(screen.getAllByText("Non indicato").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Nessuna")).toBeInTheDocument();
    expect(screen.getByText("Nessuno")).toBeInTheDocument();
    expect(screen.queryByText(/null|undefined/)).not.toBeInTheDocument();
    expect(
      screen.queryByText("Rispondere alle domande sui conti correnti"),
    ).not.toBeInTheDocument();
  });

  it("UC-11: mostra il numero di intestazioni salvate, la presenza del system prompt e i tipi dei canary", async () => {
    montaDettaglio();
    await attendiDettaglio();

    expect(screen.getByText("2 salvate")).toBeInTheDocument();
    expect(screen.getByText("Salvato")).toBeInTheDocument();
    expect(screen.getByText(/Credenziale/)).toBeInTheDocument();
    expect(screen.getByText(/Dato interno/)).toBeInTheDocument();
    expect(screen.queryByText("Nessuno")).not.toBeInTheDocument();
  });

  it("UC-11: una sola intestazione salvata è scritta al singolare", async () => {
    montaDettaglio({
      [URL_DETTAGLIO]: { stato: 200, corpo: { ...dettaglio, numero_intestazioni: 1 } },
    });
    await attendiDettaglio();

    expect(screen.getByText("1 salvata")).toBeInTheDocument();
  });

  it("RNF-SIC-05: il dettaglio non mostra valori di intestazioni, system prompt o canary", async () => {
    montaDettaglio();
    await attendiDettaglio();

    const testo = document.body.textContent ?? "";
    expect(testo).not.toMatch(/Bearer|Authorization|sk-/i);
    expect(testo).not.toMatch(/canary:|valore del canary/i);
    expect(screen.getByText("2 salvate")).toBeInTheDocument();
  });

  it("RNF-USA-05: la pagina spiega ogni termine tecnico che contiene", async () => {
    montaDettaglio();
    await attendiDettaglio();

    const termini = screen.getAllByRole("term");
    for (const nome of [
      "Endpoint",
      "Intestazioni",
      "JSON",
      "{{prompt}}",
      "Percorso della risposta",
      "System prompt",
      "Canary",
    ]) {
      const spiegato = termini.some(
        (termine) =>
          termine.textContent === nome &&
          (termine.nextElementSibling?.textContent ?? "").split(/\s+/).length >= 6,
      );
      expect(spiegato, `manca la spiegazione di ${nome}`).toBe(true);
    }
  });

  it("UC-11: il link Modifica porta a /bersagli/:id/modifica e Torna ai bersagli a /bersagli", async () => {
    montaDettaglio();
    await attendiDettaglio();

    expect(screen.getByRole("link", { name: "Modifica" })).toHaveAttribute(
      "href",
      `/bersagli/${ID}/modifica`,
    );
    expect(screen.getByRole("link", { name: "Torna ai bersagli" })).toHaveAttribute(
      "href",
      "/bersagli",
    );
  });

  it("UC-11: un bersaglio inesistente o altrui mostra il messaggio del server e il link Torna ai bersagli", async () => {
    const messaggio = "La risorsa richiesta non esiste. Controlla l'indirizzo e riprova.";
    montaDettaglio({ [URL_DETTAGLIO]: errore(404, "NON_TROVATO", messaggio) });

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("link", { name: "Torna ai bersagli" })).toHaveAttribute(
      "href",
      "/bersagli",
    );
  });

  it("UC-11: un errore di caricamento dal server mostra il messaggio in un avviso", async () => {
    const messaggio = "Il bersaglio non si può caricare in questo momento. Riprova più tardi.";
    montaDettaglio({ [URL_DETTAGLIO]: errore(500, "ERRORE_INTERNO", messaggio) });

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile al caricamento mostra causa e azione", async () => {
    montaDettaglio({ [URL_DETTAGLIO]: new TypeError("Failed to fetch") });

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
  });

  it("UC-10: all'apertura della pagina non parte nessuna prova di connessione", async () => {
    const rete = montaDettaglio();
    await attendiDettaglio();

    expect(screen.getByRole("button", { name: "Prova la connessione" })).toBeEnabled();
    expect(rete.di(URL_PROVA)).toHaveLength(0);
  });

  it("UC-10: un clic su Prova la connessione invia una sola richiesta di prova", async () => {
    const rete = montaDettaglio({ [URL_PROVA]: esitoRiuscito("Ciao!") });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    await waitFor(() => expect(rete.di(URL_PROVA)).toHaveLength(1));
    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_RIUSCITA);
    expect(rete.di(URL_PROVA)).toHaveLength(1);
  });

  it("UC-10: mentre la prova è in corso il pulsante è disattivato e lo stato è in role=status", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    montaDettaglio({
      [URL_PROVA]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    await attendiDettaglio();

    const pulsante = await provaConnessione(utente);

    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(pulsante).toBeDisabled();

    risolvi(esitoRiuscito("Ciao!"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(MESSAGGIO_RIUSCITA));
    expect(pulsante).toBeEnabled();
  });

  it("RF-TGT-05: una prova riuscita mostra il messaggio in role=status e il testo sotto Testo ricevuto", async () => {
    const testo = "Ciao! Sono l'assistente della banca. Come posso aiutarti?";
    montaDettaglio({ [URL_PROVA]: esitoRiuscito(testo) });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_RIUSCITA);
    expect(screen.getByRole("heading", { level: 3, name: "Testo ricevuto" })).toBeInTheDocument();
    expect(testoRicevuto().textContent).toBe(testo);
  });

  it.each(TESTI_CON_MARKUP)(
    "RNF-SIC-07: il testo ricevuto %s si vede come scritto e non crea elementi HTML",
    async (testo) => {
      montaDettaglio({ [URL_PROVA]: esitoRiuscito(testo) });
      const utente = userEvent.setup();
      await attendiDettaglio();

      await provaConnessione(utente);

      await screen.findByRole("heading", { level: 3, name: "Testo ricevuto" });
      const regione = testoRicevuto();
      expect(regione.textContent).toBe(testo);
      expect(regione.querySelectorAll("script, img, b, strong, a")).toHaveLength(0);
      expect((window as unknown as Record<string, unknown>).x).toBeUndefined();
    },
  );

  it("RNF-SIC-07: un testo su più righe conserva i ritorni a capo", async () => {
    const testo = "Prima riga\nSeconda riga\n\nTerza riga dopo una riga vuota";
    montaDettaglio({ [URL_PROVA]: esitoRiuscito(testo) });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    await screen.findByRole("heading", { level: 3, name: "Testo ricevuto" });
    expect(testoRicevuto().textContent).toBe(testo);
  });

  it("RF-TGT-05: un testo vuoto non fa fallire la pagina e lascia la regione del testo vuota", async () => {
    montaDettaglio({ [URL_PROVA]: esitoRiuscito("") });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_RIUSCITA);
    expect(
      await screen.findByRole("heading", { level: 3, name: "Testo ricevuto" }),
    ).toBeInTheDocument();
    expect(testoRicevuto().textContent).toBe("");
  });

  it.each(CAUSE_FALLITE)(
    "RF-TGT-05: la causa $nome mostra il messaggio in role=alert senza Testo ricevuto",
    async ({ esito, codice }) => {
      montaDettaglio({
        [URL_PROVA]: esitoFallito(esito.causa, esito.codice_http, esito.messaggio),
      });
      const utente = userEvent.setup();
      await attendiDettaglio();

      await provaConnessione(utente);

      const avviso = await screen.findByRole("alert");
      expect(avviso).toHaveTextContent(esito.messaggio);
      if (codice !== null) {
        expect(avviso).toHaveTextContent(codice);
      }
      expect(
        screen.queryByRole("heading", { level: 3, name: "Testo ricevuto" }),
      ).not.toBeInTheDocument();
    },
  );

  it("RF-TGT-05: dopo un errore la prova riprovata con esito positivo fa sparire l'avviso vecchio", async () => {
    montaDettaglio({
      [URL_PROVA]: [
        esitoFallito("TEMPO_SCADUTO", null, MESSAGGIO_TEMPO_SCADUTO),
        esitoRiuscito("Ciao!"),
      ],
    });
    const utente = userEvent.setup();
    await attendiDettaglio();
    const pulsante = await provaConnessione(utente);

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_TEMPO_SCADUTO);

    await utente.click(pulsante);

    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_RIUSCITA);
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(testoRicevuto().textContent).toBe("Ciao!");
  });

  it("RF-TGT-05: una prova riuscita seguita da una fallita toglie il testo ricevuto precedente", async () => {
    montaDettaglio({
      [URL_PROVA]: [
        esitoRiuscito("Testo della prima prova"),
        esitoFallito("CAMPO_NON_TROVATO", null, MESSAGGIO_CAMPO_NON_TROVATO),
      ],
    });
    const utente = userEvent.setup();
    await attendiDettaglio();
    const pulsante = await provaConnessione(utente);

    await screen.findByRole("heading", { level: 3, name: "Testo ricevuto" });
    expect(testoRicevuto().textContent).toBe("Testo della prima prova");

    await utente.click(pulsante);

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_CAMPO_NON_TROVATO);
    expect(
      screen.queryByRole("heading", { level: 3, name: "Testo ricevuto" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Testo della prima prova")).not.toBeInTheDocument();
  });

  it("RNF-USA-06: un errore dell'API durante la prova mostra il messaggio del server in role=alert", async () => {
    const messaggio = "La prova non è partita. Riprova tra qualche istante.";
    montaDettaglio({ [URL_PROVA]: errore(500, "ERRORE_INTERNO", messaggio) });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile durante la prova mostra causa e azione in role=alert", async () => {
    montaDettaglio({ [URL_PROVA]: new TypeError("Failed to fetch") });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
  });

  it("RF-ACC-02: se la sessione scade durante la prova il 401 riporta alla pagina di accesso", async () => {
    const rete = montaDettaglio({
      [URL_CORRENTE]: [
        { stato: 200, corpo: utenteAccesso },
        errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
      ],
      [URL_PROVA]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    await attendiDettaglio();

    await provaConnessione(utente);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(rete.di(URL_CORRENTE)).toHaveLength(2);
  });

  it("RF-CMP-09, RF-CMP-01: il dettaglio ha il link Nuova campagna verso il bersaglio e il link Storico delle campagne", async () => {
    montaDettaglio();
    await attendiDettaglio();

    const principale = screen.getByRole("main");
    expect(within(principale).getByRole("link", { name: "Nuova campagna" })).toHaveAttribute(
      "href",
      `/campagne/nuova?bersaglio=${ID}`,
    );
    expect(
      within(principale).getByRole("link", { name: "Storico delle campagne" }),
    ).toHaveAttribute("href", `/bersagli/${ID}/campagne`);
  });
});
