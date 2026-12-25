import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, simulaRete } from "../../prove/rete";

const utenteCreato = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const email = "utente@esempio.test";
const passwordValida = "abcdefghijkl"; // 12 caratteri: il minimo ammesso
const passwordCorta = "abcdefghijk"; // 11 caratteri: sotto il minimo

const URL_REGISTRAZIONE = "POST /api/account/registrazione";
const URL_ACCESSO = "POST /api/account/accesso";
const URL_CORRENTE = "GET /api/account/corrente";

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function campoEmail() {
  return screen.getByLabelText("Email");
}

function campoPassword() {
  return screen.getByLabelText("Password");
}

function casellaAccettazione() {
  return screen.getByRole("checkbox", { name: /termini d'uso/i });
}

function pulsanteCrea() {
  return screen.getByRole("button", { name: "Crea account" });
}

async function compila(
  utente: ReturnType<typeof userEvent.setup>,
  valori: { email: string; password: string },
  accetta = true,
) {
  await utente.type(campoEmail(), valori.email);
  await utente.type(campoPassword(), valori.password);
  if (accetta) {
    await utente.click(casellaAccettazione());
  }
}

describe("Registrazione (/registrazione)", () => {
  it("RF-ACC-01: mostra il titolo Registrati, i campi Email e Password, la casella di accettazione e Crea account", async () => {
    simulaRete();
    montaApplicazione("/registrazione");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Registrati" }),
    ).toBeInTheDocument();
    expect(campoEmail()).toBeInTheDocument();
    expect(campoPassword()).toBeInTheDocument();
    expect(casellaAccettazione()).not.toBeChecked();
    expect(pulsanteCrea()).toBeInTheDocument();
  });

  it("RF-ACC-01: la casella ha come nome accessibile sia i termini d'uso sia l'informativa", async () => {
    simulaRete();
    montaApplicazione("/registrazione");

    const casella = await screen.findByRole("checkbox", { name: /termini d'uso/i });
    expect(casella).toHaveAccessibleName(/termini d'uso/i);
    expect(casella).toHaveAccessibleName(/informativa/i);
  });

  it("RNF-USA-05: la password spiega nella stessa pagina che serve almeno 12 caratteri", async () => {
    simulaRete();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    expect(campoPassword()).toHaveAccessibleDescription(/almeno 12 caratteri/i);
  });

  it("RF-ACC-01: i link a termini d'uso e informativa puntano alle pagine e aprono una nuova scheda", async () => {
    simulaRete();
    montaApplicazione("/registrazione");

    const termini = await screen.findByRole("link", { name: /termini d'uso/i });
    const informativa = screen.getByRole("link", { name: /informativa sulla privacy/i });
    expect(termini).toHaveAttribute("href", "/termini");
    expect(termini).toHaveAttribute("target", "_blank");
    expect(informativa).toHaveAttribute("href", "/informativa");
    expect(informativa).toHaveAttribute("target", "_blank");
  });

  it("RF-ACC-01: senza la casella accettata non invia nulla e mostra che serve l'accettazione", async () => {
    const rete = simulaRete({ [URL_REGISTRAZIONE]: { stato: 201, corpo: utenteCreato } });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida }, false);
    await utente.click(pulsanteCrea());

    expect(await screen.findByText(/accettazione|accettare/i)).toBeInTheDocument();
    expect(rete.di(URL_REGISTRAZIONE)).toHaveLength(0);
    expect(rete.di(URL_ACCESSO)).toHaveLength(0);
  });

  it("RF-ACC-01: con la casella accettata invia email, password e accetta_termini true", async () => {
    const rete = simulaRete({
      [URL_REGISTRAZIONE]: { stato: 201, corpo: utenteCreato },
      [URL_ACCESSO]: { stato: 200, corpo: utenteCreato },
      [URL_CORRENTE]: [{ stato: 401 }, { stato: 200, corpo: utenteCreato }],
      "GET /api/bersagli": { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    await waitFor(() => expect(rete.di(URL_REGISTRAZIONE)).toHaveLength(1));
    expect(rete.di(URL_REGISTRAZIONE)[0]?.corpo).toEqual({
      email,
      password: passwordValida,
      accetta_termini: true,
    });
  });

  it("RF-ACC-01, UC-02 3: dopo la registrazione accede da sé con le stesse credenziali, va a /bersagli, mostra l'elenco dei bersagli e l'email in testata", async () => {
    const rete = simulaRete({
      [URL_REGISTRAZIONE]: { stato: 201, corpo: utenteCreato },
      [URL_ACCESSO]: { stato: 200, corpo: utenteCreato },
      [URL_CORRENTE]: [{ stato: 401 }, { stato: 200, corpo: utenteCreato }],
      "GET /api/bersagli": { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    expect(await screen.findByRole("heading", { level: 1, name: "Bersagli" })).toBeInTheDocument();
    expect(await screen.findByText(email)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Registrati" })).not.toBeInTheDocument();
    expect(rete.di(URL_ACCESSO)[0]?.corpo).toEqual({ email, password: passwordValida });
  });

  it("RF-ACC-01: password di 12 caratteri inviata al server e password di 11 rifiutata dal server con messaggio collegato al campo", async () => {
    const messaggio = "La password deve avere almeno 12 caratteri.";
    const rete = simulaRete({
      [URL_REGISTRAZIONE]: [
        {
          stato: 422,
          corpo: { errore: { codice: "PASSWORD_NON_VALIDA", messaggio, campo: "password" } },
        },
        { stato: 201, corpo: utenteCreato },
      ],
      [URL_ACCESSO]: { stato: 200, corpo: utenteCreato },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordCorta });
    await utente.click(pulsanteCrea());

    const password = await screen.findByLabelText("Password");
    await waitFor(() => expect(password).toHaveAttribute("aria-invalid", "true"));
    expect(password).toHaveAccessibleDescription(expect.stringContaining(messaggio));
    expect(rete.di(URL_REGISTRAZIONE)[0]?.corpo).toMatchObject({ password: passwordCorta });

    // Il limite è 12: con 12 caratteri il server accetta e la registrazione va a buon fine.
    await utente.clear(campoPassword());
    await utente.type(campoPassword(), passwordValida);
    await utente.click(pulsanteCrea());
    await waitFor(() => expect(rete.di(URL_REGISTRAZIONE)).toHaveLength(2));
    expect(rete.di(URL_REGISTRAZIONE)[1]?.corpo).toMatchObject({ password: passwordValida });
  });

  it("RF-ACC-01: email già registrata (409) mostra il messaggio collegato al campo Email e conserva i valori", async () => {
    const messaggio = "Esiste già un account con questa email. Accedi oppure usa un'altra email.";
    simulaRete({
      [URL_REGISTRAZIONE]: {
        stato: 409,
        corpo: { errore: { codice: "EMAIL_GIA_REGISTRATA", messaggio, campo: "email" } },
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    const campo = await screen.findByLabelText("Email");
    await waitFor(() => expect(campo).toHaveAttribute("aria-invalid", "true"));
    expect(campo).toHaveAccessibleDescription(expect.stringContaining(messaggio));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(campoEmail()).toHaveValue(email);
    expect(campoPassword()).toHaveValue(passwordValida);
  });

  it("RF-ACC-01: email non valida (422 campo email) mostra il messaggio collegato al campo Email", async () => {
    const messaggio = "L'indirizzo email non è valido. Controlla che contenga una @ e un dominio.";
    simulaRete({
      [URL_REGISTRAZIONE]: {
        stato: 422,
        corpo: { errore: { codice: "EMAIL_NON_VALIDA", messaggio, campo: "email" } },
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email: "utente-senza-chiocciola", password: passwordValida });
    await utente.click(pulsanteCrea());

    const campo = await screen.findByLabelText("Email");
    await waitFor(() => expect(campo).toHaveAttribute("aria-invalid", "true"));
    expect(campo).toHaveAccessibleDescription(expect.stringContaining(messaggio));
    expect(campoEmail()).toHaveValue("utente-senza-chiocciola");
  });

  it("RF-ACC-01: errore senza campo collegato (422 TERMINI_NON_ACCETTATI) mostra il messaggio in un avviso", async () => {
    const messaggio = "Per creare l'account devi accettare i termini d'uso e l'informativa.";
    simulaRete({
      [URL_REGISTRAZIONE]: {
        stato: 422,
        corpo: {
          errore: { codice: "TERMINI_NON_ACCETTATI", messaggio, campo: "accetta_termini" },
        },
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(messaggio);
    expect(campoEmail()).not.toHaveAttribute("aria-invalid", "true");
    expect(campoPassword()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("RNF-USA-06: errore del server senza messaggio mostra una causa e un'azione, senza dettagli interni", async () => {
    simulaRete({
      [URL_REGISTRAZIONE]: {
        stato: 500,
        corpo: 'Traceback (most recent call last): File "app.py", line 12, in crea',
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(avviso).not.toHaveTextContent(/traceback|file "|line 12/i);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile mostra un avviso con causa e azione", async () => {
    simulaRete({ [URL_REGISTRAZIONE]: new TypeError("Failed to fetch") });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.click(pulsanteCrea());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
  });

  it("RF-ACC-01: il pulsante Crea account resta in attesa finché il server non risponde e invia una sola richiesta al doppio clic", async () => {
    const copione: Copione = () => new Promise(() => {});
    const rete = simulaRete({ [URL_REGISTRAZIONE]: copione });
    const utente = userEvent.setup();
    montaApplicazione("/registrazione");

    await screen.findByRole("heading", { level: 1, name: "Registrati" });
    await compila(utente, { email, password: passwordValida });
    await utente.dblClick(pulsanteCrea());

    await waitFor(() => expect(rete.di(URL_REGISTRAZIONE)).toHaveLength(1));
    expect(pulsanteCrea()).toBeDisabled();
  });
});
