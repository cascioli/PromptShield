import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { simulaRete } from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_USCITA = "POST /api/account/uscita";

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function testata(): HTMLElement {
  return screen.getByRole("banner");
}

describe("Testata", () => {
  it("RF-ACC-02: senza sessione mostra i link Accedi e Registrati e non il pulsante Esci", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaApplicazione("/");

    expect(await within(testata()).findByRole("link", { name: "Accedi" })).toBeInTheDocument();
    expect(within(testata()).getByRole("link", { name: "Registrati" })).toBeInTheDocument();
    expect(within(testata()).queryByRole("button", { name: "Esci" })).not.toBeInTheDocument();
  });

  it("RF-ACC-02: mentre GET /api/account/corrente è in attesa non mostra né i link né Esci", async () => {
    let risolvi: (risposta: { stato: number; corpo?: unknown }) => void = () => {};
    simulaRete({
      [URL_CORRENTE]: () =>
        new Promise((resolve) => {
          risolvi = resolve;
        }),
    });
    montaApplicazione("/");

    // La testata c'è davvero: l'assenza dei link è dovuta all'attesa, non a una pagina vuota.
    expect(within(testata()).getByRole("link", { name: "PromptShield" })).toBeInTheDocument();
    expect(within(testata()).queryByRole("link", { name: "Accedi" })).not.toBeInTheDocument();
    expect(within(testata()).queryByRole("link", { name: "Registrati" })).not.toBeInTheDocument();
    expect(within(testata()).queryByRole("button", { name: "Esci" })).not.toBeInTheDocument();

    risolvi({ stato: 401 });
    expect(await within(testata()).findByRole("link", { name: "Accedi" })).toBeInTheDocument();
    expect(within(testata()).getByRole("link", { name: "Registrati" })).toBeInTheDocument();
  });

  it("RF-ACC-02: con sessione mostra l'email e il pulsante Esci, e nasconde i link Accedi e Registrati", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso } });
    montaApplicazione("/");

    expect(await within(testata()).findByText(utenteAccesso.email)).toBeInTheDocument();
    expect(within(testata()).getByRole("button", { name: "Esci" })).toBeInTheDocument();
    expect(within(testata()).queryByRole("link", { name: "Accedi" })).not.toBeInTheDocument();
    expect(within(testata()).queryByRole("link", { name: "Registrati" })).not.toBeInTheDocument();
  });

  it("RF-ACC-01: il link Registrati porta alla pagina di registrazione", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    const utente = userEvent.setup();
    montaApplicazione("/");

    await utente.click(await within(testata()).findByRole("link", { name: "Registrati" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Registrati" }),
    ).toBeInTheDocument();
  });

  it("RF-ACC-02: il link Accedi porta alla pagina di accesso", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    const utente = userEvent.setup();
    montaApplicazione("/");

    await utente.click(await within(testata()).findByRole("link", { name: "Accedi" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("RF-ACC-04: con sessione l'email in testata è un link alla pagina dell'account", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso } });
    const utente = userEvent.setup();
    montaApplicazione("/");

    const collegamento = await within(testata()).findByRole("link", { name: utenteAccesso.email });
    expect(collegamento).toHaveAttribute("href", "/account");

    await utente.click(collegamento);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Il tuo account" }),
    ).toBeInTheDocument();
  });

  it("RF-ACC-02: Esci invia POST uscita, toglie l'email dalla testata e porta alla pagina di accesso", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: utenteAccesso }, { stato: 401 }],
      [URL_USCITA]: { stato: 204 },
    });
    const utente = userEvent.setup();
    montaApplicazione("/");

    await utente.click(await within(testata()).findByRole("button", { name: "Esci" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    await waitFor(() => expect(rete.di(URL_USCITA)).toHaveLength(1));
    expect(within(testata()).queryByRole("button", { name: "Esci" })).not.toBeInTheDocument();
    expect(within(testata()).queryByText(utenteAccesso.email)).not.toBeInTheDocument();
    expect(await within(testata()).findByRole("link", { name: "Accedi" })).toBeInTheDocument();
    expect(within(testata()).getByRole("link", { name: "Registrati" })).toBeInTheDocument();
  });

  it("RNF-USA-06: se l'uscita non riesce lo dice e la sessione risulta ancora aperta", async () => {
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
      [URL_USCITA]: new TypeError("Failed to fetch"),
    });
    const utente = userEvent.setup();
    montaApplicazione("/");

    await utente.click(await within(testata()).findByRole("button", { name: "Esci" }));

    expect(await within(testata()).findByRole("alert")).toHaveTextContent(/riprova/i);
    expect(within(testata()).getByText(utenteAccesso.email)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "Accedi" })).not.toBeInTheDocument();
  });

  it("RF-ACC-02: se la sessione è già scaduta Esci porta comunque alla pagina di accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
      [URL_USCITA]: { stato: 401 },
    });
    const utente = userEvent.setup();
    montaApplicazione("/");

    await utente.click(await within(testata()).findByRole("button", { name: "Esci" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});
