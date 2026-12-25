import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Chiamata, type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;
type Utente = ReturnType<typeof userEvent.setup>;
type StatoAccount = "ATTIVO" | "SOSPESO";

/** Utente nella forma di GET /api/amministrazione/utenti. */
type UtenteApi = {
  id: string;
  email: string;
  ruolo: "UTENTE" | "AMMINISTRATORE";
  stato: StatoAccount;
  registrato_il: string;
};

const amministratore: UtenteApi = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "amministratore@esempio.test",
  ruolo: "AMMINISTRATORE",
  stato: "ATTIVO",
  registrato_il: "2026-12-01T09:00:00Z",
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_UTENTI = "GET /api/amministrazione/utenti";
const MESSAGGIO_ERRORE_LISTA = "Gli utenti non sono disponibili. Riprova tra poco.";
const MESSAGGIO_ERRORE_RICERCA = "La ricerca non è riuscita. Riprova tra poco.";
const RICERCA_CON_CARATTERI_SPECIALI = "a+b%_@x";

function sospensione(id: string): string {
  return `POST /api/amministrazione/utenti/${id}/sospensione`;
}

function riattivazione(id: string): string {
  return `POST /api/amministrazione/utenti/${id}/riattivazione`;
}

/** Utente di prova: email u001@…, u002@… in ordine, così le pagine da 50 si distinguono. */
function fixtureUtente(numero: number, sovrascritture: Partial<UtenteApi> = {}): UtenteApi {
  return {
    id: `22222222-2222-4222-8222-${String(numero).padStart(12, "0")}`,
    email: `u${String(numero).padStart(3, "0")}@esempio.test`,
    ruolo: "UTENTE",
    stato: "ATTIVO",
    registrato_il: "2026-12-01T09:00:00Z",
    ...sovrascritture,
  };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

/** Pagina della lista come la restituisce l'API: ricerca per parte dell'email, dopo, limite (50 di default). */
function paginaUtenti(utenti: UtenteApi[], url: URL): RispostaFinta {
  const cerca = (url.searchParams.get("email") ?? "").toLowerCase();
  const dopo = url.searchParams.get("dopo");
  const limite = Number(url.searchParams.get("limite") ?? "50");
  const pagina = utenti
    .filter((utente) => utente.email.toLowerCase().includes(cerca))
    .filter((utente) => dopo === null || utente.email > dopo)
    .sort((a, b) => (a.email < b.email ? -1 : 1))
    .slice(0, limite);
  return { stato: 200, corpo: pagina };
}

/** Sospensione e riattivazione aggiornano l'utente nell'archivio della prova e restituiscono l'utente. */
function azioniSuiUtenti(utenti: UtenteApi[]): Mappa {
  const mappa: Mappa = {};
  for (const utente of utenti) {
    mappa[sospensione(utente.id)] = () => {
      utente.stato = "SOSPESO";
      return { stato: 200, corpo: { ...utente } };
    };
    mappa[riattivazione(utente.id)] = () => {
      utente.stato = "ATTIVO";
      return { stato: 200, corpo: { ...utente } };
    };
  }
  return mappa;
}

/** Rete con l'amministratore autenticato, la lista dell'archivio e le azioni; `mappa` sostituisce. */
function montaRete(utenti: UtenteApi[], mappa: Mappa = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_UTENTI]: (url) => paginaUtenti(utenti, url),
    ...azioniSuiUtenti(utenti),
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={["/amministrazione/utenti"]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function parametri(chiamata: Chiamata | undefined): URLSearchParams {
  return new URLSearchParams(chiamata?.ricerca ?? "");
}

function campoCerca(): HTMLElement {
  return screen.getByRole("textbox", { name: "Cerca per email" });
}

function pulsanteCerca(): HTMLElement {
  return screen.getByRole("button", { name: "Cerca" });
}

function pulsanteSospendi(email: string): HTMLElement {
  return screen.getByRole("button", { name: `Sospendi ${email}` });
}

function pulsanteRiattiva(email: string): HTMLElement {
  return screen.getByRole("button", { name: `Riattiva ${email}` });
}

/** La riga della tabella che contiene l'email. */
function rigaDi(email: string): HTMLElement {
  const riga = screen.getByText(email, { selector: "th, td" }).closest("tr");
  if (riga === null) {
    throw new Error(`Nessuna riga per ${email}`);
  }
  return riga;
}

/** Righe dati della tabella, senza l'intestazione. */
function righeDati(): HTMLElement[] {
  return screen.getAllByRole("row").slice(1);
}

/** Risposta che il test decide quando vuole: tiene la richiesta in attesa. */
function attesaRisposta() {
  let rispondi: (risposta: RispostaFinta) => void = () => {};
  const attesa = new Promise<RispostaFinta>((risolvi) => {
    rispondi = risolvi;
  });
  return { attesa, rispondi: (risposta: RispostaFinta) => rispondi(risposta) };
}

describe("Pagina Utenti: elenco e ricerca (RF-ADM-01, contratto #16)", () => {
  it("contratto #16: la pagina ha il campo Cerca per email, il pulsante Cerca e la tabella con le colonne previste", async () => {
    const rete = montaRete([fixtureUtente(1), amministratore]);
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Utenti" })).toBeInTheDocument();
    expect(campoCerca()).toBeInTheDocument();
    expect(pulsanteCerca()).toBeInTheDocument();
    const tabella = await screen.findByRole("table");
    expect(
      within(tabella)
        .getAllByRole("columnheader")
        .map((colonna) => colonna.textContent),
    ).toEqual(["Email", "Ruolo", "Stato", "Registrato il", "Azioni"]);
    await screen.findByText(fixtureUtente(1).email);
    const primaRichiesta = parametri(rete.di(URL_UTENTI)[0]);
    expect(primaRichiesta.get("email") ?? "").toBe("");
    expect(primaRichiesta.has("dopo")).toBe(false);
  });

  it("contratto #16: mentre la lista carica compare un messaggio di attesa, senza righe né Nessun utente trovato", async () => {
    const { attesa, rispondi } = attesaRisposta();
    montaRete([fixtureUtente(1)], { [URL_UTENTI]: () => attesa });
    montaPagina();

    // Prima del titolo c'è il "Caricamento" della sessione, che non è quello della pagina
    await screen.findByRole("heading", { level: 1, name: "Utenti" });
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(screen.queryByText(fixtureUtente(1).email)).not.toBeInTheDocument();
    expect(screen.queryByText("Nessun utente trovato.")).not.toBeInTheDocument();

    await act(async () => rispondi({ stato: 200, corpo: [fixtureUtente(1)] }));
    expect(await screen.findByText(fixtureUtente(1).email)).toBeInTheDocument();
  });

  it("contratto #16: se non ci sono utenti la pagina dice Nessun utente trovato", async () => {
    montaRete([]);
    montaPagina();

    expect(await screen.findByText("Nessun utente trovato.")).toBeInTheDocument();
  });

  it("RF-ADM-01, contratto #16: cercando 'a+b%_@x' la richiesta porta email esattamente con quel testo, codificato", async () => {
    const rete = montaRete([fixtureUtente(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText(fixtureUtente(1).email);

    await utente.type(campoCerca(), RICERCA_CON_CARATTERI_SPECIALI);
    await utente.click(pulsanteCerca());

    expect(await screen.findByText("Nessun utente trovato.")).toBeInTheDocument();
    const ultima = rete.di(URL_UTENTI).at(-1);
    expect(parametri(ultima).get("email")).toBe(RICERCA_CON_CARATTERI_SPECIALI);
  });

  it("RF-ADM-01, RNF-USA-06, contratto #16: se la ricerca fallisce compare un alert e il testo cercato resta nel campo", async () => {
    montaRete([fixtureUtente(1)], {
      [URL_UTENTI]: (url) =>
        url.searchParams.get("email") === null
          ? paginaUtenti([fixtureUtente(1)], url)
          : errore(500, "ERRORE_INTERNO", MESSAGGIO_ERRORE_RICERCA),
    });
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText(fixtureUtente(1).email);

    await utente.type(campoCerca(), RICERCA_CON_CARATTERI_SPECIALI);
    await utente.click(pulsanteCerca());

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(MESSAGGIO_ERRORE_RICERCA)).toBeInTheDocument();
    expect(campoCerca()).toHaveValue(RICERCA_CON_CARATTERI_SPECIALI);
  });

  it("contratto #16: se il caricamento fallisce compare l'alert con il messaggio e Riprova richiede la lista", async () => {
    const rete = montaRete([fixtureUtente(1)], {
      [URL_UTENTI]: [
        errore(500, "ERRORE_INTERNO", MESSAGGIO_ERRORE_LISTA),
        (url) => paginaUtenti([fixtureUtente(1)], url),
      ],
    });
    const utente = userEvent.setup();
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(MESSAGGIO_ERRORE_LISTA)).toBeInTheDocument();
    await utente.click(within(avviso).getByRole("button", { name: "Riprova" }));

    expect(await screen.findByText(fixtureUtente(1).email)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(rete.di(URL_UTENTI)).toHaveLength(2);
  });

  it("RF-ACC-02, contratto #16: se la lista risponde 401 per sessione scaduta, la pagina porta ad Accedi", async () => {
    montaRete([fixtureUtente(1)], {
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_UTENTI]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("contratto #16: con 50 utenti c'è Mostra altri; premendolo chiede dopo con l'ultima email ricevuta e aggiunge i successivi", async () => {
    const utenti = Array.from({ length: 53 }, (_, indice) => fixtureUtente(indice + 1));
    const rete = montaRete(utenti);
    const utente = userEvent.setup();
    montaPagina();

    await screen.findByText(fixtureUtente(50).email);
    expect(righeDati()).toHaveLength(50);
    await utente.click(screen.getByRole("button", { name: "Mostra altri" }));

    await screen.findByText(fixtureUtente(53).email);
    const seconda = parametri(rete.di(URL_UTENTI)[1]);
    expect(seconda.get("dopo")).toBe(fixtureUtente(50).email);
    expect(righeDati()).toHaveLength(53);
    expect(screen.getByText(fixtureUtente(1).email)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mostra altri" })).not.toBeInTheDocument();
  });

  it("contratto #16: con meno di 50 utenti non c'è Mostra altri", async () => {
    montaRete([fixtureUtente(1), fixtureUtente(2), fixtureUtente(3)]);
    montaPagina();

    await screen.findByText(fixtureUtente(3).email);
    expect(screen.queryByRole("button", { name: "Mostra altri" })).not.toBeInTheDocument();
  });

  it("contratto #16: se Mostra altri risponde dopo una nuova ricerca, i suoi utenti non si aggiungono ai risultati", async () => {
    const utenti = Array.from({ length: 53 }, (_, indice) => fixtureUtente(indice + 1));
    const { attesa, rispondi } = attesaRisposta();
    montaRete(utenti, {
      [URL_UTENTI]: (url) => (url.searchParams.has("dopo") ? attesa : paginaUtenti(utenti, url)),
    });
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText(fixtureUtente(50).email);

    await utente.click(screen.getByRole("button", { name: "Mostra altri" }));
    await utente.type(campoCerca(), fixtureUtente(7).email);
    await utente.click(pulsanteCerca());
    await waitFor(() => expect(righeDati()).toHaveLength(1));
    await act(async () => rispondi({ stato: 200, corpo: [fixtureUtente(51)] }));

    expect(righeDati()).toHaveLength(1);
    expect(screen.getByText(fixtureUtente(7).email)).toBeInTheDocument();
    expect(screen.queryByText(fixtureUtente(51).email)).not.toBeInTheDocument();
  });

  it("contratto #16: una nuova ricerca riparte dall'inizio: niente dopo e la lista non si somma a quella precedente", async () => {
    const utenti = Array.from({ length: 53 }, (_, indice) => fixtureUtente(indice + 1));
    const rete = montaRete(utenti);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText(fixtureUtente(50).email);
    await utente.click(screen.getByRole("button", { name: "Mostra altri" }));
    await screen.findByText(fixtureUtente(53).email);

    await utente.type(campoCerca(), "u");
    await utente.click(pulsanteCerca());

    await waitFor(() => expect(righeDati()).toHaveLength(50));
    const ultima = rete.di(URL_UTENTI).at(-1);
    expect(parametri(ultima).has("dopo")).toBe(false);
    expect(parametri(ultima).get("email")).toBe("u");
    expect(screen.queryByText(fixtureUtente(53).email)).not.toBeInTheDocument();
  });
});

describe("Sospensione e riattivazione degli account (RF-ADM-01, RNF-SIC-04, contratto #16)", () => {
  it("RF-ADM-01, RNF-SIC-04: la propria riga non ha pulsanti, le altre hanno Sospendi", async () => {
    montaRete([fixtureUtente(1), amministratore]);
    montaPagina();

    await screen.findByText(fixtureUtente(1).email);
    expect(within(rigaDi(amministratore.email)).queryAllByRole("button")).toHaveLength(0);
    expect(pulsanteSospendi(fixtureUtente(1).email)).toBeInTheDocument();
  });

  it("RF-ADM-01, contratto #16: Sospendi chiede conferma in pagina e prima di Conferma la sospensione non parte nessuna richiesta", async () => {
    const rete = montaRete([fixtureUtente(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await utente.click(
      await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
    );

    expect(
      screen.getByText(
        `Sospendere ${fixtureUtente(1).email}? Non potrà più accedere e le sue campagne in corso si fermeranno.`,
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Conferma la sospensione" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Annulla" })).toBeInTheDocument();
    expect(rete.di(sospensione(fixtureUtente(1).id))).toHaveLength(0);
  });

  it("RF-ADM-01, contratto #16: Annulla chiude la conferma, non invia nulla e riporta il fuoco al pulsante Sospendi", async () => {
    const rete = montaRete([fixtureUtente(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await utente.click(
      await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
    );

    await utente.click(screen.getByRole("button", { name: "Annulla" }));

    expect(
      screen.queryByRole("button", { name: "Conferma la sospensione" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Annulla" })).not.toBeInTheDocument();
    expect(rete.di(sospensione(fixtureUtente(1).id))).toHaveLength(0);
    expect(pulsanteSospendi(fixtureUtente(1).email)).toHaveFocus();
  });

  it("RF-ADM-01, contratto #16: Conferma la sospensione manda una richiesta sola; poi la riga mostra Sospeso con Riattiva e l'esito è in status", async () => {
    const rete = montaRete([fixtureUtente(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await utente.click(
      await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
    );

    await utente.click(screen.getByRole("button", { name: "Conferma la sospensione" }));

    const esito = await screen.findByRole("status");
    await waitFor(() => expect(esito.textContent).toBe("Account sospeso."));
    expect(rete.di(sospensione(fixtureUtente(1).id))).toHaveLength(1);
    expect(within(rigaDi(fixtureUtente(1).email)).getByText(/^sospeso$/i)).toBeInTheDocument();
    expect(pulsanteRiattiva(fixtureUtente(1).email)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` })).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Conferma la sospensione" }),
    ).not.toBeInTheDocument();
  });

  it("RF-ADM-01, contratto #16: con doppio clic su Conferma parte una sola richiesta e il pulsante è disattivato durante l'invio", async () => {
    const { attesa, rispondi } = attesaRisposta();
    const rete = montaRete([fixtureUtente(1)], {
      [sospensione(fixtureUtente(1).id)]: () => attesa,
    });
    const utente = userEvent.setup();
    montaPagina();
    await utente.click(
      await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
    );

    await utente.dblClick(screen.getByRole("button", { name: "Conferma la sospensione" }));

    expect(screen.getByRole("button", { name: "Conferma la sospensione" })).toBeDisabled();
    expect(rete.di(sospensione(fixtureUtente(1).id))).toHaveLength(1);
    await act(async () =>
      rispondi({ stato: 200, corpo: { ...fixtureUtente(1), stato: "SOSPESO" } }),
    );
    expect(
      await screen.findByRole("button", { name: `Riattiva ${fixtureUtente(1).email}` }),
    ).toBeInTheDocument();
    expect(rete.di(sospensione(fixtureUtente(1).id))).toHaveLength(1);
  });

  it.each([
    ["409", "ACCOUNT_PROPRIO", "Non puoi sospendere il tuo stesso account."],
    ["404", "NON_TROVATO", "L'utente non esiste più. Ricarica la lista."],
  ])(
    "RF-ADM-01, RNF-USA-06, contratto #16: se la sospensione risponde %s l'alert dà il messaggio dell'API e l'utente resta attivo",
    async (stato, codice, messaggio) => {
      montaRete([fixtureUtente(1)], {
        [sospensione(fixtureUtente(1).id)]: errore(Number(stato), codice, messaggio),
      });
      const utente = userEvent.setup();
      montaPagina();
      await utente.click(
        await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
      );
      await utente.click(screen.getByRole("button", { name: "Conferma la sospensione" }));

      const avviso = await screen.findByRole("alert");
      expect(within(avviso).getByText(messaggio)).toBeInTheDocument();
      expect(screen.queryByRole("status")).toBeNull();
      expect(pulsanteSospendi(fixtureUtente(1).email)).toBeInTheDocument();
      expect(screen.queryByText(/^sospeso$/i)).not.toBeInTheDocument();
    },
  );

  it("RF-ACC-02, contratto #16: se la sospensione risponde 401 la pagina porta ad Accedi", async () => {
    montaRete([fixtureUtente(1)], {
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [sospensione(fixtureUtente(1).id)]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await utente.click(
      await screen.findByRole("button", { name: `Sospendi ${fixtureUtente(1).email}` }),
    );
    await utente.click(screen.getByRole("button", { name: "Conferma la sospensione" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("RF-ADM-01, contratto #16: Riattiva non chiede conferma, parte subito e la riga torna Attivo con Sospendi", async () => {
    const sospeso = fixtureUtente(1, { stato: "SOSPESO" });
    const rete = montaRete([sospeso]);
    const utente: Utente = userEvent.setup();
    montaPagina();

    await utente.click(await screen.findByRole("button", { name: `Riattiva ${sospeso.email}` }));

    const esito = await screen.findByRole("status");
    await waitFor(() => expect(esito.textContent).toBe("Account riattivato."));
    expect(rete.di(riattivazione(sospeso.id))).toHaveLength(1);
    expect(rete.di(sospensione(sospeso.id))).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Conferma la sospensione" })).toBeNull();
    expect(screen.queryByText(/^Sospendere /)).toBeNull();
    expect(within(rigaDi(sospeso.email)).queryByText(/^sospeso$/i)).toBeNull();
    expect(pulsanteSospendi(sospeso.email)).toBeInTheDocument();
  });
});
