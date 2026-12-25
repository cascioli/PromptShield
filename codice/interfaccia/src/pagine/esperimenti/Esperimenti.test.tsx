import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { simulaRete } from "../../prove/rete";

const amministratore = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "amministratore@esempio.test",
  ruolo: "AMMINISTRATORE",
};
const utenteNormale = {
  id: "11111111-1111-4111-8111-111111111112",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_DIFESE = "GET /api/esperimenti/difese";
const URL_CAMPIONI = "GET /api/esperimenti/campioni";
const URL_CONFRONTI = "GET /api/esperimenti/esperimenti";
const URL_BERSAGLI_ESPERIMENTI = "GET /api/bersagli";

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function menuPrincipale(): HTMLElement {
  return screen.getByRole("navigation", { name: "Menu principale" });
}

function testata(): HTMLElement {
  return screen.getByRole("banner");
}

describe("Menu di Esperimenti (UC-29)", () => {
  it("UC-29: l'amministratore vede nel menu la voce Esperimenti, che porta a /esperimenti", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/");

    const voce = await within(menuPrincipale()).findByRole("link", { name: "Esperimenti" });
    expect(voce).toHaveAttribute("href", "/esperimenti");
  });

  it("UC-29: nel menu la voce Esperimenti segue Bersagli (ordine 80 dopo 10)", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/");

    await within(menuPrincipale()).findByRole("link", { name: "Esperimenti" });
    const nomi = within(menuPrincipale())
      .getAllByRole("link")
      .map((link) => link.textContent);
    expect(nomi.indexOf("Bersagli")).toBeGreaterThanOrEqual(0);
    expect(nomi.indexOf("Esperimenti")).toBeGreaterThan(nomi.indexOf("Bersagli"));
  });

  it("RF-DEM-04: nel menu principale non c'è una voce per i campioni: restano le voci già previste", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/");

    await within(menuPrincipale()).findByRole("link", { name: "Esperimenti" });
    expect(
      within(menuPrincipale()).queryByRole("link", { name: "Campioni etichettati" }),
    ).not.toBeInTheDocument();
  });

  it("UC-29: un utente normale non vede la voce Esperimenti nel menu", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
    montaApplicazione("/");

    // La sessione è caricata e il menu è davvero reso (Bersagli è per tutti): solo così
    // l'assenza della voce Esperimenti conta.
    expect(await within(testata()).findByText(utenteNormale.email)).toBeInTheDocument();
    expect(within(menuPrincipale()).getByRole("link", { name: "Bersagli" })).toBeInTheDocument();
    expect(
      within(menuPrincipale()).queryByRole("link", { name: "Esperimenti" }),
    ).not.toBeInTheDocument();
  });

  it("UC-29: un visitatore senza sessione non vede la voce Esperimenti nel menu", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 401 } });
    montaApplicazione("/");

    expect(await within(testata()).findByRole("link", { name: "Accedi" })).toBeInTheDocument();
    expect(within(menuPrincipale()).getByRole("link", { name: "Bersagli" })).toBeInTheDocument();
    expect(
      within(menuPrincipale()).queryByRole("link", { name: "Esperimenti" }),
    ).not.toBeInTheDocument();
  });
});

describe("Accesso a Esperimenti (UC-29, solo amministratore)", () => {
  it.each([["/esperimenti"], ["/esperimenti/difese"]])(
    "RF-ACC-02, UC-29: senza sessione la pagina %s porta a /accesso e non chiede dati degli esperimenti",
    async (percorso) => {
      const rete = simulaRete({ [URL_CORRENTE]: { stato: 401 } });
      montaApplicazione(percorso);

      expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
      expect(
        rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
      ).toHaveLength(0);
    },
  );

  it.each([["/esperimenti"], ["/esperimenti/difese"]])(
    "UC-29: un utente normale su %s vede Pagina riservata e nessuna chiamata a /api/esperimenti",
    async (percorso) => {
      const rete = simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
      montaApplicazione(percorso);

      expect(
        await screen.findByRole("heading", { level: 1, name: "Pagina riservata" }),
      ).toBeInTheDocument();
      expect(screen.getByText("Questa pagina è riservata all'amministratore.")).toBeInTheDocument();
      expect(screen.queryByRole("heading", { level: 1, name: /Esperimenti|Difese/ })).toBeNull();
      expect(
        rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
      ).toHaveLength(0);
    },
  );

  it("UC-29: il link Torna all'inizio della pagina riservata porta a /", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: utenteNormale } });
    const utente = userEvent.setup();
    montaApplicazione("/esperimenti");

    const link = await screen.findByRole("link", { name: "Torna all'inizio" });
    expect(link).toHaveAttribute("href", "/");

    await utente.click(link);
    expect(
      await screen.findByRole("heading", { level: 1, name: /PromptShield/ }),
    ).toBeInTheDocument();
  });

  it("RF-ACC-02, UC-29: se GET /api/esperimenti/difese risponde 401 per sessione scaduta, torna a /accesso", async () => {
    simulaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_DIFESE]: {
        stato: 401,
        corpo: {
          errore: { codice: "NON_AUTENTICATO", messaggio: "Accedi per continuare.", campo: null },
        },
      },
    });
    montaApplicazione("/esperimenti/difese");

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Pagina Esperimenti (UC-29, RF-DEM-02)", () => {
  it("UC-29: l'amministratore vede l'intestazione Esperimenti e un paragrafo che spiega a cosa servono", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/esperimenti");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Esperimenti" }),
    ).toBeInTheDocument();
    const paragrafi = within(screen.getByRole("main")).getAllByText(/\S/, { selector: "p" });
    expect(paragrafi.length).toBeGreaterThan(0);
  });

  it("RF-DEM-02, UC-29: la pagina Esperimenti ha il link Difese del chatbot dimostrativo verso /esperimenti/difese", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/esperimenti");

    await screen.findByRole("heading", { level: 1, name: "Esperimenti" });
    expect(screen.getByRole("link", { name: "Difese del chatbot dimostrativo" })).toHaveAttribute(
      "href",
      "/esperimenti/difese",
    );
  });

  it("RF-DEM-02, UC-29: il link Difese del chatbot dimostrativo apre la pagina delle difese", async () => {
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: amministratore },
      [URL_DIFESE]: {
        stato: 200,
        corpo: {
          prompt_rinforzato: false,
          sandwich: false,
          spotlighting: false,
          filtro_input: false,
          filtro_output: false,
        },
      },
    });
    const utente = userEvent.setup();
    montaApplicazione("/esperimenti");

    await utente.click(
      await screen.findByRole("link", { name: "Difese del chatbot dimostrativo" }),
    );

    expect(
      await screen.findByRole("heading", { level: 1, name: "Difese del chatbot dimostrativo" }),
    ).toBeInTheDocument();
  });

  it("RF-DEM-04, RNF-USA-05: la pagina Esperimenti ha il link Campioni etichettati verso /esperimenti/campioni, con una frase che ne spiega lo scopo", async () => {
    simulaRete({ [URL_CORRENTE]: { stato: 200, corpo: amministratore } });
    montaApplicazione("/esperimenti");

    await screen.findByRole("heading", { level: 1, name: "Esperimenti" });
    expect(screen.getByRole("link", { name: "Campioni etichettati" })).toHaveAttribute(
      "href",
      "/esperimenti/campioni",
    );
    expect(screen.getAllByText(/campione/i, { selector: "p" }).length).toBeGreaterThan(0);
  });

  it("RF-DEM-04, UC-32: il link Campioni etichettati apre la pagina dei campioni", async () => {
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: amministratore },
      [URL_CAMPIONI]: { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/esperimenti");

    await utente.click(await screen.findByRole("link", { name: "Campioni etichettati" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Campioni etichettati" }),
    ).toBeInTheDocument();
  });

  it("UC-30, RF-DEM-03: il link Esperimenti comparativi porta a /esperimenti/confronti, con la sua intestazione", async () => {
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: amministratore },
      [URL_BERSAGLI_ESPERIMENTI]: { stato: 200, corpo: [] },
      [URL_CONFRONTI]: { stato: 200, corpo: [] },
    });
    const utente = userEvent.setup();
    montaApplicazione("/esperimenti");

    const link = await screen.findByRole("link", { name: "Esperimenti comparativi" });
    expect(link).toHaveAttribute("href", "/esperimenti/confronti");

    await utente.click(link);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Esperimenti comparativi" }),
    ).toBeInTheDocument();
  });
});
