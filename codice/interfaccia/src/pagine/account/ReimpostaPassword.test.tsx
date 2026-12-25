import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type RispostaFinta, simulaRete } from "../../prove/rete";

// Token nel formato del link: caratteri base64url, 256 bit (il minimo del contratto è 128 bit)
const TOKEN = "Zq3_kP8wR-tN2vB7xL4mJ9cF0hY5sD1gA6uE8iO2pW4";
const URL_REIMPOSTAZIONE = "POST /api/account/reimpostazione";
const PASSWORD = "nuova-password-1234";

const MESSAGGIO_LINK_NON_VALIDO =
  "Il link non è valido: è già stato usato, è scaduto o ne è stato chiesto uno nuovo. Chiedine un altro.";
const MESSAGGIO_PASSWORD_FUORI_REGOLE = "La password deve avere tra 12 e 128 caratteri.";

// Posizione vista dal router: la sonda si aggiorna a ogni render, quindi riflette l'indirizzo corrente
const posizione = { percorso: "", hash: "" };

function SondaPosizione() {
  const { pathname, hash } = useLocation();
  posizione.percorso = pathname;
  posizione.hash = hash;
  return null;
}

function montaApplicazione(percorso: string) {
  posizione.percorso = "";
  posizione.hash = "";
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
      <SondaPosizione />
    </MemoryRouter>,
  );
}

function campoPassword() {
  return screen.getByLabelText("Nuova password");
}

function pulsanteSalva() {
  return screen.getByRole("button", { name: "Salva la password" });
}

async function attendiPagina() {
  return screen.findByRole("heading", { level: 1, name: "Scegli una nuova password" });
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

/** Testo delle descrizioni collegate al campo (aiuto ed errore) tramite aria-describedby. */
function descrizioneDel(campo: HTMLElement): string {
  return (campo.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");
}

describe("Scegli una nuova password (/reimposta-password)", () => {
  it("RF-ACC-03: mostra il titolo Scegli una nuova password, il campo Nuova password e il pulsante Salva la password", async () => {
    simulaRete();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    expect(await attendiPagina()).toBeInTheDocument();
    expect(campoPassword()).toBeInTheDocument();
    expect(pulsanteSalva()).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe("Scegli una nuova password - PromptShield"));
  });

  it("RF-ACC-03: il campo Nuova password è di tipo password, con autocomplete new-password e l'aiuto sulla lunghezza", async () => {
    simulaRete();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    expect(campoPassword()).toHaveAttribute("type", "password");
    expect(campoPassword()).toHaveAttribute("autocomplete", "new-password");
    expect(campoPassword()).toHaveAccessibleDescription("Deve avere almeno 12 caratteri.");
  });

  it("RNF-USA-05: la pagina non mostra la parola token all'utente", async () => {
    simulaRete();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    expect(within(screen.getByRole("main")).queryByText(/token/i)).not.toBeInTheDocument();
  });

  it("RF-ACC-03: il token letto dal frammento è inviato così com'è, insieme alla password, in una sola richiesta", async () => {
    const rete = simulaRete({ [URL_REIMPOSTAZIONE]: { stato: 204 } });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    await screen.findByRole("status");
    expect(rete.di(URL_REIMPOSTAZIONE)).toHaveLength(1);
    expect(rete.di(URL_REIMPOSTAZIONE)[0]?.corpo).toEqual({ token: TOKEN, password: PASSWORD });
  });

  it("RF-ACC-03: il token viene tolto dalla barra degli indirizzi dopo il caricamento, ma resta utilizzabile per inviare la password", async () => {
    const rete = simulaRete({ [URL_REIMPOSTAZIONE]: { stato: 204 } });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await waitFor(() => expect(posizione.hash).toBe(""));
    expect(posizione.percorso).toBe("/reimposta-password");

    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    expect(await screen.findByRole("status")).toHaveTextContent("Password cambiata.");
    expect(rete.di(URL_REIMPOSTAZIONE)[0]?.corpo).toEqual({ token: TOKEN, password: PASSWORD });
  });

  it("RF-ACC-03: con 204 mostra Password cambiata. e il link Accedi, senza più il modulo", async () => {
    simulaRete({ [URL_REIMPOSTAZIONE]: { stato: 204 } });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    const stato = await screen.findByRole("status");
    expect(stato).toHaveTextContent(/^Password cambiata\.$/);
    // Anche la testata ha un link "Accedi": qui serve quello della pagina
    expect(within(screen.getByRole("main")).getByRole("link", { name: "Accedi" })).toHaveAttribute(
      "href",
      "/accesso",
    );
    expect(screen.queryByRole("button", { name: "Salva la password" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Nuova password")).not.toBeInTheDocument();
  });

  it("RF-ACC-03: mentre la richiesta è in corso il pulsante è disattivato e un doppio clic invia una sola richiesta", async () => {
    let risolvi: (risposta: RispostaFinta) => void = () => {};
    const rete = simulaRete({
      [URL_REIMPOSTAZIONE]: () =>
        new Promise<RispostaFinta>((resolve) => {
          risolvi = resolve;
        }),
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.dblClick(pulsanteSalva());

    await waitFor(() => expect(rete.di(URL_REIMPOSTAZIONE)).toHaveLength(1));
    expect(pulsanteSalva()).toBeDisabled();

    risolvi({ stato: 204 });
    expect(await screen.findByRole("status")).toHaveTextContent("Password cambiata.");
    expect(rete.di(URL_REIMPOSTAZIONE)).toHaveLength(1);
  });

  it("RF-ACC-03: password fuori dalle regole (11 caratteri): il 422 mostra l'errore accanto al campo, con il fuoco sul campo", async () => {
    simulaRete({
      [URL_REIMPOSTAZIONE]: errore(
        422,
        "PASSWORD_NON_VALIDA",
        MESSAGGIO_PASSWORD_FUORI_REGOLE,
        "password",
      ),
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), "abcdefghijk"); // 11 caratteri: sotto il minimo di 12
    await utente.click(pulsanteSalva());

    await waitFor(() => expect(campoPassword()).toHaveFocus());
    expect(campoPassword()).toHaveAttribute("aria-invalid", "true");
    expect(descrizioneDel(campoPassword())).toContain(MESSAGGIO_PASSWORD_FUORI_REGOLE);
    expect(screen.getByText(MESSAGGIO_PASSWORD_FUORI_REGOLE, { exact: false })).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("RF-ACC-03: dopo il 422 sulla password il link resta utilizzabile: con una password valida la seconda richiesta usa lo stesso token e riesce", async () => {
    const rete = simulaRete({
      [URL_REIMPOSTAZIONE]: [
        errore(422, "PASSWORD_NON_VALIDA", MESSAGGIO_PASSWORD_FUORI_REGOLE, "password"),
        { stato: 204 },
      ],
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), "abcdefghijk");
    await utente.click(pulsanteSalva());
    await screen.findByText(MESSAGGIO_PASSWORD_FUORI_REGOLE, { exact: false });

    await utente.clear(campoPassword());
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    expect(await screen.findByRole("status")).toHaveTextContent("Password cambiata.");
    expect(rete.di(URL_REIMPOSTAZIONE)).toHaveLength(2);
    expect(rete.di(URL_REIMPOSTAZIONE)[0]?.corpo).toEqual({
      token: TOKEN,
      password: "abcdefghijk",
    });
    expect(rete.di(URL_REIMPOSTAZIONE)[1]?.corpo).toEqual({ token: TOKEN, password: PASSWORD });
  });

  it.each([12, 128])(
    "RF-ACC-03: una password di %i caratteri rispetta le regole e viene inviata così com'è",
    async (lunghezza) => {
      const password = "x".repeat(lunghezza);
      const rete = simulaRete({ [URL_REIMPOSTAZIONE]: { stato: 204 } });
      const utente = userEvent.setup();
      montaApplicazione(`/reimposta-password#token=${TOKEN}`);

      await attendiPagina();
      await utente.type(campoPassword(), password);
      await utente.click(pulsanteSalva());

      expect(await screen.findByRole("status")).toHaveTextContent("Password cambiata.");
      expect(rete.di(URL_REIMPOSTAZIONE)[0]?.corpo).toEqual({ token: TOKEN, password });
    },
  );

  it.each([11, 129])(
    "RF-ACC-03: una password di %i caratteri è fuori dalle regole: il server la rifiuta con 422 e il campo mostra l'errore",
    async (lunghezza) => {
      const password = "x".repeat(lunghezza);
      const rete = simulaRete({
        [URL_REIMPOSTAZIONE]: errore(
          422,
          "PASSWORD_NON_VALIDA",
          MESSAGGIO_PASSWORD_FUORI_REGOLE,
          "password",
        ),
      });
      const utente = userEvent.setup();
      montaApplicazione(`/reimposta-password#token=${TOKEN}`);

      await attendiPagina();
      await utente.type(campoPassword(), password);
      await utente.click(pulsanteSalva());

      await waitFor(() => expect(campoPassword()).toHaveFocus());
      expect(descrizioneDel(campoPassword())).toContain(MESSAGGIO_PASSWORD_FUORI_REGOLE);
      expect(rete.di(URL_REIMPOSTAZIONE)[0]?.corpo).toEqual({ token: TOKEN, password });
    },
  );

  it("RF-ACC-03: un link non valido (LINK_NON_VALIDO) mostra un avviso con il messaggio del server e il link Chiedi un nuovo link", async () => {
    simulaRete({
      [URL_REIMPOSTAZIONE]: errore(400, "LINK_NON_VALIDO", MESSAGGIO_LINK_NON_VALIDO),
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGGIO_LINK_NON_VALIDO);
    expect(screen.getByRole("link", { name: "Chiedi un nuovo link" })).toHaveAttribute(
      "href",
      "/recupera-password",
    );
  });

  it.each([
    ["il frammento manca", "/reimposta-password"],
    ["il token è vuoto", "/reimposta-password#token="],
  ])(
    "RF-ACC-03: se %s mostra l'avviso con il link Chiedi un nuovo link, senza modulo e senza richieste",
    async (_descrizione, percorso) => {
      const rete = simulaRete();
      montaApplicazione(percorso);

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Chiedi un nuovo link" })).toHaveAttribute(
        "href",
        "/recupera-password",
      );
      expect(screen.queryByLabelText("Nuova password")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Salva la password" })).not.toBeInTheDocument();
      expect(rete.chiamate.filter((chiamata) => chiamata.metodo === "POST")).toHaveLength(0);
    },
  );

  it("RNF-SIC-07: il messaggio di LINK_NON_VALIDO con markup compare come testo, senza essere interpretato", async () => {
    const conMarkup = "<b>grassetto</b> <img src=x onerror=alert(1)> **Chiedine un altro**";
    simulaRete({ [URL_REIMPOSTAZIONE]: errore(400, "LINK_NON_VALIDO", conMarkup) });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(conMarkup);
    expect(avviso.querySelector("b")).toBeNull();
    expect(avviso.querySelector("img")).toBeNull();
  });

  it("RNF-USA-06: se la piattaforma non è raggiungibile mostra un avviso con causa e azione, e il modulo resta utilizzabile", async () => {
    const rete = simulaRete({
      [URL_REIMPOSTAZIONE]: [new TypeError("Failed to fetch"), { stato: 204 }],
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/non è raggiungibile/i);
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(pulsanteSalva()).toBeEnabled();
    expect(campoPassword()).toHaveValue(PASSWORD);

    await utente.click(pulsanteSalva());
    expect(await screen.findByRole("status")).toHaveTextContent("Password cambiata.");
    expect(rete.di(URL_REIMPOSTAZIONE)).toHaveLength(2);
    expect(rete.di(URL_REIMPOSTAZIONE)[1]?.corpo).toEqual({ token: TOKEN, password: PASSWORD });
  });

  it("RNF-USA-06: un errore 500 senza messaggio mostra un avviso con azione, senza tracce interne, e il modulo resta utilizzabile", async () => {
    simulaRete({
      [URL_REIMPOSTAZIONE]: {
        stato: 500,
        corpo: 'Traceback (most recent call last): File "account.py", line 97, in reimposta',
      },
    });
    const utente = userEvent.setup();
    montaApplicazione(`/reimposta-password#token=${TOKEN}`);

    await attendiPagina();
    await utente.type(campoPassword(), PASSWORD);
    await utente.click(pulsanteSalva());

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/riprova/i);
    expect(avviso).not.toHaveTextContent(/traceback|account\.py|line 97/i);
    expect(pulsanteSalva()).toBeEnabled();
    expect(campoPassword()).toHaveValue(PASSWORD);
  });
});
