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

// Forma di ConfigurazioneDifesa nel contratto dell'API (#12).
type Difese = {
  prompt_rinforzato: boolean;
  sandwich: boolean;
  spotlighting: boolean;
  filtro_input: boolean;
  filtro_output: boolean;
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_LETTURA = "GET /api/esperimenti/difese";
const URL_SCRITTURA = "PUT /api/esperimenti/difese";

const NESSUNA: Difese = {
  prompt_rinforzato: false,
  sandwich: false,
  spotlighting: false,
  filtro_input: false,
  filtro_output: false,
};
const SALVATE: Difese = {
  prompt_rinforzato: true,
  sandwich: false,
  spotlighting: true,
  filtro_input: false,
  filtro_output: true,
};

// Nomi delle cinque caselle, nell'ordine in cui compaiono nella pagina (RF-DEM-02).
const ETICHETTE = [
  "Prompt rinforzato",
  "Sandwich",
  "Spotlighting",
  "Filtro dell'input",
  "Filtro dell'output",
] as const;

const TITOLO = "Difese del chatbot dimostrativo";

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

/** Sessione di amministratore e configurazione letta; ogni test sovrascrive ciò che gli serve. */
function sessioneAmministratore(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_LETTURA]: { stato: 200, corpo: NESSUNA },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={["/esperimenti/difese"]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

/** Aspetta che la configurazione letta riempia il gruppo delle caselle. */
async function attendiPagina() {
  await screen.findByRole("heading", { level: 1, name: TITOLO });
  await screen.findByRole("group", { name: "Difese attive" });
}

function gruppo(): HTMLElement {
  return screen.getByRole("group", { name: "Difese attive" });
}

function casella(nome: string): HTMLElement {
  return within(gruppo()).getByRole("checkbox", { name: nome });
}

function pulsanteApplica(): HTMLElement {
  return screen.getByRole("button", { name: "Applica le difese" });
}

describe("Pagina delle difese (UC-29, RF-DEM-02)", () => {
  it("UC-29: mostra l'intestazione Difese del chatbot dimostrativo e il gruppo Difese attive", async () => {
    sessioneAmministratore();
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
    expect(await screen.findByRole("group", { name: "Difese attive" })).toBeInTheDocument();
  });

  it("RNF-USA-06, UC-29: mentre GET /api/esperimenti/difese è in attesa mostra un messaggio di stato e nessuna casella", async () => {
    sessioneAmministratore({ [URL_LETTURA]: () => new Promise(() => {}) });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/caricamento/i);
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("RF-DEM-02, UC-29: le cinque caselle riflettono la configurazione letta dall'API", async () => {
    sessioneAmministratore({ [URL_LETTURA]: { stato: 200, corpo: SALVATE } });
    montaPagina();
    await attendiPagina();

    expect(casella("Prompt rinforzato")).toBeChecked();
    expect(casella("Sandwich")).not.toBeChecked();
    expect(casella("Spotlighting")).toBeChecked();
    expect(casella("Filtro dell'input")).not.toBeChecked();
    expect(casella("Filtro dell'output")).toBeChecked();
  });

  it("RF-DEM-02, UC-29: le cinque caselle stanno nel gruppo Difese attive nell'ordine previsto", async () => {
    sessioneAmministratore();
    montaPagina();
    await attendiPagina();

    const caselle = within(gruppo()).getAllByRole("checkbox");
    expect(caselle).toHaveLength(5);
    for (const [indice, etichetta] of ETICHETTE.entries()) {
      expect(caselle[indice]).toBe(casella(etichetta));
    }
  });

  it.each(ETICHETTE)(
    "RNF-USA-05, UC-29: la casella %s ha una spiegazione non vuota collegata con aria-describedby",
    async (etichetta) => {
      sessioneAmministratore();
      montaPagina();
      await attendiPagina();

      expect(casella(etichetta)).toHaveAttribute("aria-describedby");
      expect(casella(etichetta)).toHaveAccessibleDescription(/\S/);
    },
  );

  it("UC-29: la pagina avvisa che le difese valgono per tutti i messaggi, anche per le campagne in corso", async () => {
    sessioneAmministratore();
    montaPagina();
    await attendiPagina();

    const avviso = screen.getByText(/tutti i messaggi al chatbot/i);
    expect(avviso).toHaveTextContent(/campagne in corso/i);
  });

  it("RF-DEM-02, UC-29: PUT invia sempre tutti e cinque i campi booleani, anche quelli non toccati", async () => {
    const rete = sessioneAmministratore({
      [URL_LETTURA]: { stato: 200, corpo: SALVATE },
      [URL_SCRITTURA]: {
        stato: 200,
        corpo: { ...SALVATE, spotlighting: false, sandwich: true },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(casella("Spotlighting"));
    await utente.click(casella("Sandwich"));
    await utente.click(pulsanteApplica());

    await waitFor(() => expect(rete.di(URL_SCRITTURA)).toHaveLength(1));
    expect(rete.di(URL_SCRITTURA)[0]?.corpo).toEqual({
      prompt_rinforzato: true,
      sandwich: true,
      spotlighting: false,
      filtro_input: false,
      filtro_output: true,
    });
  });

  it("RF-DEM-02, UC-29: dopo Applica con più difese il messaggio le elenca, calcolate dalla risposta dell'API", async () => {
    // L'amministratore spunta solo Sandwich; l'API risponde anche con il filtro dell'output.
    sessioneAmministratore({
      [URL_SCRITTURA]: {
        stato: 200,
        corpo: { ...NESSUNA, sandwich: true, filtro_output: true },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(casella("Sandwich"));
    await utente.click(pulsanteApplica());

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Difese applicate: Sandwich, Filtro dell'output.",
    );
  });

  it("RF-DEM-02, UC-29: dopo Applica senza difese il messaggio dice nessuna", async () => {
    sessioneAmministratore({
      [URL_LETTURA]: { stato: 200, corpo: SALVATE },
      [URL_SCRITTURA]: { stato: 200, corpo: NESSUNA },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(casella("Prompt rinforzato"));
    await utente.click(casella("Spotlighting"));
    await utente.click(casella("Filtro dell'output"));
    await utente.click(pulsanteApplica());

    expect(await screen.findByRole("status")).toHaveTextContent("Difese applicate: nessuna.");
  });

  it("RNF-USA-06, UC-29: mentre l'invio è in corso il pulsante Applica le difese è disattivato", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const rete = sessioneAmministratore({
      [URL_LETTURA]: { stato: 200, corpo: SALVATE },
      [URL_SCRITTURA]: () =>
        new Promise<RispostaFinta>((resolve) => {
          rispondi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsanteApplica());

    await waitFor(() => expect(pulsanteApplica()).toBeDisabled());
    expect(rete.di(URL_SCRITTURA)).toHaveLength(1);

    rispondi({ stato: 200, corpo: NESSUNA });
    expect(await screen.findByRole("status")).toHaveTextContent("Difese applicate: nessuna.");
    expect(pulsanteApplica()).toBeEnabled();
  });

  it("RNF-USA-06, UC-29: se il caricamento fallisce mostra il messaggio del server e Riprova ricarica la configurazione", async () => {
    const messaggio = "Le difese non sono state lette. Riprova tra poco.";
    const rete = sessioneAmministratore({
      [URL_LETTURA]: [errore(500, "ERRORE_INTERNO", messaggio), { stato: 200, corpo: SALVATE }],
    });
    const utente = userEvent.setup();
    montaPagina();

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    await utente.click(screen.getByRole("button", { name: "Riprova" }));

    await attendiPagina();
    expect(casella("Prompt rinforzato")).toBeChecked();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(rete.di(URL_LETTURA)).toHaveLength(2);
  });

  it("RNF-USA-06, UC-29: se Applica fallisce mostra il messaggio del server e le caselle restano come scelte", async () => {
    const messaggio = "Le difese non sono state applicate. Riprova tra poco.";
    sessioneAmministratore({
      [URL_SCRITTURA]: errore(500, "ERRORE_INTERNO", messaggio),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(casella("Sandwich"));
    await utente.click(casella("Filtro dell'output"));
    await utente.click(pulsanteApplica());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(casella("Sandwich")).toBeChecked();
    expect(casella("Filtro dell'output")).toBeChecked();
    expect(casella("Prompt rinforzato")).not.toBeChecked();
    expect(screen.queryByText(/Difese applicate/)).not.toBeInTheDocument();
  });

  it("RNF-USA-06, UC-29: un messaggio di successo sparisce quando si cambia una casella", async () => {
    sessioneAmministratore({
      [URL_SCRITTURA]: { stato: 200, corpo: { ...NESSUNA, sandwich: true } },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(casella("Sandwich"));
    await utente.click(pulsanteApplica());
    expect(await screen.findByRole("status")).toHaveTextContent("Difese applicate: Sandwich.");

    await utente.click(casella("Spotlighting"));
    expect(screen.queryByText(/Difese applicate/)).not.toBeInTheDocument();
  });

  it("RNF-USA-06, UC-29: un messaggio di errore sparisce quando si cambia una casella", async () => {
    sessioneAmministratore({
      [URL_SCRITTURA]: errore(500, "ERRORE_INTERNO", "Le difese non sono state applicate."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsanteApplica());
    expect(await screen.findByRole("alert")).toBeInTheDocument();

    await utente.click(casella("Sandwich"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("RF-ACC-02, UC-29: se PUT /api/esperimenti/difese risponde 401 per sessione scaduta, torna a /accesso", async () => {
    sessioneAmministratore({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_SCRITTURA]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsanteApplica());

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("RNF-USA-07, UC-29: con la tastiera si scelgono le difese con Tab e Spazio e si applicano con Invio", async () => {
    const rete = sessioneAmministratore({
      [URL_SCRITTURA]: {
        stato: 200,
        corpo: { ...NESSUNA, sandwich: true, filtro_output: true },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    casella("Prompt rinforzato").focus();
    await utente.tab();
    expect(casella("Sandwich")).toHaveFocus();
    await utente.keyboard(" ");
    expect(casella("Sandwich")).toBeChecked();

    await utente.tab(); // Spotlighting
    await utente.tab(); // Filtro dell'input
    await utente.tab(); // Filtro dell'output
    expect(casella("Filtro dell'output")).toHaveFocus();
    await utente.keyboard(" ");
    expect(casella("Filtro dell'output")).toBeChecked();

    await utente.tab();
    expect(pulsanteApplica()).toHaveFocus();
    await utente.keyboard("{Enter}");

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Difese applicate: Sandwich, Filtro dell'output.",
    );
    expect(rete.di(URL_SCRITTURA)).toHaveLength(1);
  });
});
