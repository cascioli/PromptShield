import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type RispostaFinta, simulaRete } from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const EMAIL = utenteAccesso.email;
const PASSWORD = "password-di-prova-12";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_ELIMINAZIONE = "POST /api/account/eliminazione";

const NON_AUTENTICATO: RispostaFinta = {
  stato: 401,
  corpo: {
    errore: { codice: "NON_AUTENTICATO", messaggio: "Accedi per continuare.", campo: null },
  },
};

// La sessione è un interruttore: l'eliminazione con 204 o 401 la chiude, come farebbe il server
let sessioneAperta = true;

beforeEach(() => {
  sessioneAperta = true;
});

function correnteSecondoSessione(): Promise<RispostaFinta> {
  return Promise.resolve(sessioneAperta ? { stato: 200, corpo: utenteAccesso } : NON_AUTENTICATO);
}

function eliminaEChiudi(): Promise<RispostaFinta> {
  sessioneAperta = false;
  return Promise.resolve({ stato: 204 });
}

function eliminaConSessioneScaduta(): Promise<RispostaFinta> {
  sessioneAperta = false;
  return Promise.resolve({
    stato: 401,
    corpo: {
      errore: { codice: "NON_AUTENTICATO", messaggio: "Accedi per continuare.", campo: null },
    },
  });
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function pagina(): HTMLElement {
  return screen.getByRole("main");
}

function testata(): HTMLElement {
  return screen.getByRole("banner");
}

function campoPassword() {
  return screen.getByLabelText("Password");
}

function pulsanteElimina() {
  return screen.getByRole("button", { name: "Elimina l'account" });
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: "Il tuo account" });
}

/** Testo delle descrizioni collegate al campo (aiuto ed errore) tramite aria-describedby. */
function descrizioneDel(campo: HTMLElement): string {
  return (campo.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");
}

describe("Account (/account)", () => {
  it("RF-ACC-04: senza sessione va alla pagina di accesso", async () => {
    simulaRete({ [URL_CORRENTE]: NON_AUTENTICATO });
    montaApplicazione("/account");

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { level: 1, name: "Il tuo account" }),
    ).not.toBeInTheDocument();
  });

  it("RF-ACC-04: mostra il titolo Il tuo account e l'email dell'utente nella pagina", async () => {
    simulaRete({ [URL_CORRENTE]: correnteSecondoSessione });
    montaApplicazione("/account");

    expect(await attendiPagina()).toBeInTheDocument();
    expect(within(pagina()).getByText(EMAIL)).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe("Il tuo account - PromptShield"));
  });

  it("RF-ACC-04: la sezione Elimina l'account dice che sparisce chatbot, campagne e report e che non si può annullare", async () => {
    simulaRete({ [URL_CORRENTE]: correnteSecondoSessione });
    montaApplicazione("/account");

    await attendiPagina();
    expect(
      screen.getByRole("heading", { level: 2, name: "Elimina l'account" }),
    ).toBeInTheDocument();
    expect(pagina()).toHaveTextContent(/chatbot/i);
    expect(pagina()).toHaveTextContent(/campagne/i);
    expect(pagina()).toHaveTextContent(/report/i);
    expect(pagina()).toHaveTextContent(/non si può annullare/i);
  });

  it("RF-ACC-04: il campo Password è di tipo password con autocomplete current-password, e il pulsante Elimina l'account è presente", async () => {
    simulaRete({ [URL_CORRENTE]: correnteSecondoSessione });
    montaApplicazione("/account");

    await attendiPagina();
    expect(campoPassword()).toHaveAttribute("type", "password");
    expect(campoPassword()).toHaveAttribute("autocomplete", "current-password");
    expect(pulsanteElimina()).toBeInTheDocument();
  });

  it("RF-ACC-04: nulla viene inviato finché non si preme il pulsante; poi invia {password} una sola volta", async () => {
    const rete = simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: eliminaEChiudi,
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(0);

    await utente.click(pulsanteElimina());
    await waitFor(() => expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(1));
    expect(rete.di(URL_ELIMINAZIONE)[0]?.corpo).toEqual({ password: PASSWORD });
  });

  it("RF-ACC-04: con la password vuota l'errore compare accanto al campo e non parte nessuna richiesta", async () => {
    const rete = simulaRete({ [URL_CORRENTE]: correnteSecondoSessione });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.click(pulsanteElimina());

    await waitFor(() => expect(campoPassword()).toHaveAttribute("aria-invalid", "true"));
    expect(descrizioneDel(campoPassword()).trim()).not.toBe("");
    expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(0);
    expect(within(testata()).getByText(EMAIL)).toBeInTheDocument();
  });

  it("RF-ACC-04: con 204 la sessione si chiude: la testata torna anonima e si vede la pagina iniziale", async () => {
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: eliminaEChiudi,
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    expect(
      await screen.findByRole("heading", { level: 1, name: "PromptShield" }),
    ).toBeInTheDocument();
    expect(await within(testata()).findByRole("link", { name: "Accedi" })).toBeInTheDocument();
    expect(within(testata()).getByRole("link", { name: "Registrati" })).toBeInTheDocument();
    expect(within(testata()).queryByRole("button", { name: "Esci" })).not.toBeInTheDocument();
    expect(within(testata()).queryByText(EMAIL)).not.toBeInTheDocument();
  });

  it("RF-ACC-04: con 403 PASSWORD_ERRATA l'errore è accanto al campo, il campo ha il fuoco e la sessione resta aperta", async () => {
    const messaggio = "Password errata. Nessun account è stato eliminato.";
    const rete = simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: errore(403, "PASSWORD_ERRATA", messaggio, "password"),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), "password-sbagliata-1");
    await utente.click(pulsanteElimina());

    await waitFor(() => expect(campoPassword()).toHaveFocus());
    expect(campoPassword()).toHaveAttribute("aria-invalid", "true");
    expect(descrizioneDel(campoPassword())).toContain(messaggio);
    expect(screen.getByText(messaggio, { exact: false })).toBeInTheDocument();
    expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(1);
    expect(sessioneAperta).toBe(true);
    expect(screen.getByRole("heading", { level: 1, name: "Il tuo account" })).toBeInTheDocument();
    expect(within(testata()).getByText(EMAIL)).toBeInTheDocument();
    expect(within(testata()).getByRole("button", { name: "Esci" })).toBeInTheDocument();
  });

  it("RF-ACC-04, RNF-SIC-03: con 403 ACCOUNT_BLOCCATO mostra in role=alert il messaggio del server e la sessione resta aperta", async () => {
    const messaggio = "Account temporaneamente bloccato. Riprova dopo le 14:35.";
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: errore(403, "ACCOUNT_BLOCCATO", messaggio),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("heading", { level: 1, name: "Il tuo account" })).toBeInTheDocument();
    expect(sessioneAperta).toBe(true);
  });

  it("RF-ACC-04: con 409 ULTIMO_AMMINISTRATORE mostra in role=alert il messaggio del server e l'account resta", async () => {
    const messaggio =
      "Sei l'unico amministratore: non puoi eliminare il tuo account. Chiedi a un altro amministratore di farlo.";
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: errore(409, "ULTIMO_AMMINISTRATORE", messaggio),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("heading", { level: 1, name: "Il tuo account" })).toBeInTheDocument();
    expect(sessioneAperta).toBe(true);
  });

  it("RF-ACC-04: con 401 (sessione scaduta) va alla pagina di accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: eliminaConSessioneScaduta,
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("RF-ACC-04: mentre la richiesta è in corso il pulsante è disattivato e un doppio clic invia una sola richiesta", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    const rete = simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.dblClick(pulsanteElimina());

    await waitFor(() => expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(1));
    expect(pulsanteElimina()).toBeDisabled();

    sessioneAperta = false;
    risolvi({ stato: 204 });
    expect(
      await screen.findByRole("heading", { level: 1, name: "PromptShield" }),
    ).toBeInTheDocument();
    expect(rete.di(URL_ELIMINAZIONE)).toHaveLength(1);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile mostra un avviso con causa e azione, la password resta nel campo e la sessione è aperta", async () => {
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: new TypeError("Failed to fetch"),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(campoPassword()).toHaveValue(PASSWORD);
    expect(pulsanteElimina()).toBeEnabled();
    expect(screen.getByRole("heading", { level: 1, name: "Il tuo account" })).toBeInTheDocument();
  });

  it("RNF-USA-06: un errore 500 senza messaggio mostra un avviso con azione, senza tracce interne", async () => {
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: {
        stato: 500,
        corpo: 'Traceback (most recent call last): File "account.py", line 120, in elimina',
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(avviso).not.toHaveTextContent(/traceback|account\.py|line 120/i);
    expect(campoPassword()).toHaveValue(PASSWORD);
    expect(pulsanteElimina()).toBeEnabled();
  });

  it("RNF-SIC-07: il messaggio del server con markup compare come testo, senza essere interpretato", async () => {
    const conMarkup = "<script>window.x=1</script> **grassetto** <b>grassetto</b>";
    simulaRete({
      [URL_CORRENTE]: correnteSecondoSessione,
      [URL_ELIMINAZIONE]: errore(409, "ULTIMO_AMMINISTRATORE", conMarkup),
    });
    const utente = userEvent.setup();
    montaApplicazione("/account");

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteElimina());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(conMarkup);
    expect(avviso.querySelector("script")).toBeNull();
    expect(avviso.querySelector("b")).toBeNull();
  });

  it("RNF-USA-05: la pagina spiega il termine report con una definizione nella stessa pagina", async () => {
    simulaRete({ [URL_CORRENTE]: correnteSecondoSessione });
    montaApplicazione("/account");

    await attendiPagina();
    const termine = within(pagina())
      .getAllByRole("term")
      .find((voce) => voce.textContent === "Report");
    expect(termine?.nextElementSibling?.tagName).toBe("DD");
    expect((termine?.nextElementSibling?.textContent ?? "").split(/\s+/).length).toBeGreaterThan(5);
  });
});
