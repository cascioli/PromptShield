import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type RispostaFinta, simulaRete } from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const email = "utente@esempio.test";
const password = "abcdefghijkl";

const URL_ACCESSO = "POST /api/account/accesso";
const URL_CORRENTE = "GET /api/account/corrente";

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

function pulsanteAccedi() {
  return screen.getByRole("button", { name: "Accedi" });
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: "Accedi" });
}

describe("Accesso (/accesso)", () => {
  it("RF-ACC-02: mostra il titolo Accedi, i campi Email e Password e il pulsante Accedi", async () => {
    simulaRete();
    montaApplicazione("/accesso");

    expect(await attendiPagina()).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(pulsanteAccedi()).toBeInTheDocument();
  });

  it("RF-ACC-03: il link Password dimenticata? porta alla pagina per recuperare la password", async () => {
    simulaRete();
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    const link = screen.getByRole("link", { name: "Password dimenticata?" });
    expect(link).toHaveAttribute("href", "/recupera-password");

    await utente.click(link);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Recupera la password" }),
    ).toBeInTheDocument();
  });

  it("RF-ACC-02: il campo Password è di tipo password con autocomplete current-password", async () => {
    simulaRete();
    montaApplicazione("/accesso");

    await attendiPagina();
    const campo = screen.getByLabelText("Password");
    expect(campo).toHaveAttribute("type", "password");
    expect(campo).toHaveAttribute("autocomplete", "current-password");
  });

  it("RF-ACC-02, UC-02 3: con credenziali corrette invia email e password, va a /bersagli, mostra l'elenco dei bersagli e l'email in testata", async () => {
    const rete = simulaRete({
      [URL_ACCESSO]: { stato: 200, corpo: utenteAccesso },
      [URL_CORRENTE]: [{ stato: 401 }, { stato: 200, corpo: utenteAccesso }],
      "GET /api/bersagli": { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.click(pulsanteAccedi());

    expect(await screen.findByRole("heading", { level: 1, name: "Bersagli" })).toBeInTheDocument();
    expect(await screen.findByText(email)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Esci" })).toBeInTheDocument();
    expect(rete.di(URL_ACCESSO)).toHaveLength(1);
    expect(rete.di(URL_ACCESSO)[0]?.corpo).toEqual({ email, password });
  });

  it("UC-02 2b: credenziali errate mostrano il messaggio del server in un avviso e restano sulla pagina", async () => {
    const messaggio = "Email o password non corrette.";
    simulaRete({ [URL_ACCESSO]: errore(401, "CREDENZIALI_ERRATE", messaggio) });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), "password-sbagliata-1");
    await utente.click(pulsanteAccedi());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(messaggio);
    expect(screen.getByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Esci" })).not.toBeInTheDocument();
  });

  it("UC-02 2a: account bloccato mostra il messaggio del server con l'orario per riprovare", async () => {
    const messaggio = "Account temporaneamente bloccato. Riprova dopo le 14:35.";
    simulaRete({ [URL_ACCESSO]: errore(403, "ACCOUNT_BLOCCATO", messaggio) });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.click(pulsanteAccedi());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });

  it("UC-02 2c: account sospeso mostra il messaggio del server così com'è", async () => {
    const messaggio =
      "Account sospeso dall'amministratore. Per informazioni scrivi al contatto indicato nell'informativa.";
    simulaRete({ [URL_ACCESSO]: errore(403, "ACCOUNT_SOSPESO", messaggio) });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.click(pulsanteAccedi());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });

  it("RF-ACC-02: mentre la richiesta è in corso il pulsante Accedi è disattivato e un doppio clic invia una sola richiesta", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    const rete = simulaRete({
      [URL_ACCESSO]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
      [URL_CORRENTE]: [{ stato: 401 }, { stato: 200, corpo: utenteAccesso }],
      "GET /api/bersagli": { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.dblClick(pulsanteAccedi());

    await waitFor(() => expect(rete.di(URL_ACCESSO)).toHaveLength(1));
    expect(pulsanteAccedi()).toBeDisabled();

    risolvi({ stato: 200, corpo: utenteAccesso });
    expect(await screen.findByText(email)).toBeInTheDocument();
    expect(rete.di(URL_ACCESSO)).toHaveLength(1);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile mostra un avviso con causa e azione", async () => {
    simulaRete({ [URL_ACCESSO]: new TypeError("Failed to fetch") });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.click(pulsanteAccedi());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
  });

  it("RNF-USA-06: errore del server senza messaggio mostra una causa e un'azione, senza dettagli interni", async () => {
    simulaRete({
      [URL_ACCESSO]: {
        stato: 500,
        corpo: 'Traceback (most recent call last): File "auth.py", line 40, in accedi',
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/accesso");

    await attendiPagina();
    await utente.type(screen.getByLabelText("Email"), email);
    await utente.type(screen.getByLabelText("Password"), password);
    await utente.click(pulsanteAccedi());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(avviso).not.toHaveTextContent(/traceback|auth\.py|line 40/i);
  });
});
