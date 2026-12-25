import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type RispostaFinta, simulaRete } from "../../prove/rete";

const URL_RECUPERO = "POST /api/account/recupero";
const EMAIL = "utente@esempio.test";
const MESSAGGIO_202 =
  "Se l'indirizzo è registrato, ti abbiamo inviato un link per scegliere una nuova password. Controlla anche la posta indesiderata.";
const MESSAGGIO_500 =
  "Il link non è stato inviato per un problema interno. Riprova tra qualche minuto.";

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

function pulsanteInvia() {
  return screen.getByRole("button", { name: "Invia il link" });
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: "Recupera la password" });
}

function messaggio(stato: number, testo: string): RispostaFinta {
  return { stato, corpo: { messaggio: testo } };
}

describe("Recupera la password (/recupera-password)", () => {
  it("RF-ACC-03: mostra il titolo Recupera la password, il campo Email e il pulsante Invia il link", async () => {
    simulaRete();
    montaApplicazione("/recupera-password");

    expect(await attendiPagina()).toBeInTheDocument();
    expect(campoEmail()).toBeInTheDocument();
    expect(pulsanteInvia()).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe("Recupera la password - PromptShield"));
  });

  it("RF-ACC-03: il campo Email è di tipo email con autocomplete email", async () => {
    simulaRete();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    expect(campoEmail()).toHaveAttribute("type", "email");
    expect(campoEmail()).toHaveAttribute("autocomplete", "email");
  });

  it("RF-ACC-03: invia {email} una sola volta e mostra il messaggio dell'API in role=status", async () => {
    const rete = simulaRete({ [URL_RECUPERO]: messaggio(202, MESSAGGIO_202) });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.click(pulsanteInvia());

    const stato = await screen.findByRole("status");
    expect(stato).toHaveTextContent(MESSAGGIO_202);
    expect(rete.di(URL_RECUPERO)).toHaveLength(1);
    expect(rete.di(URL_RECUPERO)[0]?.corpo).toEqual({ email: EMAIL });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    ["un indirizzo inesistente", "inesistente@esempio.test"],
    ["un indirizzo non valido", "non-una-email"],
  ])(
    "RF-ACC-03: per %s l'API risponde 202 come per un account registrato e la pagina mostra lo stesso messaggio",
    async (_descrizione, indirizzo) => {
      const rete = simulaRete({ [URL_RECUPERO]: messaggio(202, MESSAGGIO_202) });
      const utente = userEvent.setup();
      montaApplicazione("/recupera-password");

      await attendiPagina();
      await utente.type(campoEmail(), indirizzo);
      await utente.click(pulsanteInvia());

      expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_202);
      expect(rete.di(URL_RECUPERO)[0]?.corpo).toEqual({ email: indirizzo });
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    },
  );

  it("RF-ACC-03: mentre la richiesta è in corso il pulsante è disattivato e un doppio clic invia una sola richiesta", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    const rete = simulaRete({
      [URL_RECUPERO]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.dblClick(pulsanteInvia());

    await waitFor(() => expect(rete.di(URL_RECUPERO)).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Invia il link" })).toBeDisabled();

    risolvi({ stato: 202, corpo: { messaggio: MESSAGGIO_202 } });
    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_202);
    expect(rete.di(URL_RECUPERO)).toHaveLength(1);
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile mostra un avviso con causa e azione, e il modulo resta utilizzabile", async () => {
    const rete = simulaRete({
      [URL_RECUPERO]: [new TypeError("Failed to fetch"), messaggio(202, MESSAGGIO_202)],
    });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.click(pulsanteInvia());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(pulsanteInvia()).toBeEnabled();
    expect(campoEmail()).toHaveValue(EMAIL);

    await utente.click(pulsanteInvia());
    expect(await screen.findByRole("status")).toHaveTextContent(MESSAGGIO_202);
    expect(rete.di(URL_RECUPERO)).toHaveLength(2);
    expect(rete.di(URL_RECUPERO)[1]?.corpo).toEqual({ email: EMAIL });
  });

  it("RNF-USA-06: un errore 500 senza messaggio mostra un avviso con azione, senza tracce interne, e il modulo resta utilizzabile", async () => {
    simulaRete({
      [URL_RECUPERO]: {
        stato: 500,
        corpo: 'Traceback (most recent call last): File "account.py", line 61, in recupera',
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.click(pulsanteInvia());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(avviso).not.toHaveTextContent(/traceback|account\.py|line 61/i);
    expect(pulsanteInvia()).toBeEnabled();
    expect(campoEmail()).toHaveValue(EMAIL);
  });

  it("RNF-USA-06: un messaggio 500 del server, se presente, è mostrato così com'è in role=alert", async () => {
    simulaRete({
      [URL_RECUPERO]: {
        stato: 500,
        corpo: { errore: { codice: "ERRORE_INTERNO", messaggio: MESSAGGIO_500, campo: null } },
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.click(pulsanteInvia());

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_500);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("RNF-SIC-07: il messaggio ricevuto con markup compare come testo, senza essere interpretato", async () => {
    const conMarkup = "<img src=x onerror=alert(1)> **grassetto** <b>grassetto</b>";
    simulaRete({ [URL_RECUPERO]: messaggio(202, conMarkup) });
    const utente = userEvent.setup();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    await utente.type(campoEmail(), EMAIL);
    await utente.click(pulsanteInvia());

    const stato = await screen.findByRole("status");
    expect(stato).toHaveTextContent(conMarkup);
    expect(stato.querySelector("img")).toBeNull();
    expect(stato.querySelector("b")).toBeNull();
  });

  it("RNF-USA-05: la pagina non mostra la parola token all'utente", async () => {
    simulaRete();
    montaApplicazione("/recupera-password");

    await attendiPagina();
    expect(within(screen.getByRole("main")).queryByText(/token/i)).not.toBeInTheDocument();
  });
});
