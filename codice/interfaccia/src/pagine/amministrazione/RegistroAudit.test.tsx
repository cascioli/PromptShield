import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Chiamata, type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;

/** Voce nella forma di GET /api/amministrazione/audit (contratto #16). */
type VoceApi = {
  id: string;
  istante: string;
  azione: string;
  dettagli: string;
  autore: string | null;
};

const amministratore = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "amministratore@esempio.test",
  ruolo: "AMMINISTRATORE",
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_AUDIT = "GET /api/amministrazione/audit";
const URL_AZIONI = "GET /api/amministrazione/audit/azioni";
const TITOLO = "Registro di audit";
const SENZA_VOCI = "Nessuna voce con questi filtri.";
const MESSAGGIO_ERRORE = "Il registro non si legge ora. Riprova tra poco.";

/** Istante in UTC: a dicembre l'ora italiana è UTC+1, quindi 10:30 UTC è 11:30 in Italia (contratto #16). */
const ISTANTE = "2026-12-25T10:30:00Z";

/** Identificativo UUID come quelli dell'API, che cresce con il numero della voce di prova. */
function idVoce(numero: number): string {
  return `33333333-3333-4333-8333-${String(numero).padStart(12, "0")}`;
}

function voce(numero: number, sovrascritture: Partial<VoceApi> = {}): VoceApi {
  return {
    id: idVoce(numero),
    istante: ISTANTE,
    azione: "AVVIO_CAMPAGNA",
    dettagli: `Campagna di prova ${numero}`,
    autore: amministratore.email,
    ...sovrascritture,
  };
}

/** 53 voci, dalla più recente (la numero 1000): la prima pagina ne ha 50, la seconda 3. */
const VOCI_DI_PROVA = Array.from({ length: 53 }, (_, indice) => voce(1000 - indice));

function errore(stato: number, codice: string, messaggio: string, campo: string | null = null) {
  return { stato, corpo: { errore: { codice, messaggio, campo } } } satisfies RispostaFinta;
}

/** Pagina come la restituisce l'API: dalla più recente, dopo l'id ricevuto, al massimo `limite` (50 di default). */
function paginaAudit(voci: VoceApi[], url: URL): RispostaFinta {
  const dopo = url.searchParams.get("dopo");
  const limite = Number(url.searchParams.get("limite") ?? "50");
  const attese = dopo === null ? voci : voci.filter((voce) => voce.id < dopo);
  return { stato: 200, corpo: attese.slice(0, limite) };
}

function montaRete(voci: VoceApi[], mappa: Mappa = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_AUDIT]: (url) => paginaAudit(voci, url),
    [URL_AZIONI]: { stato: 200, corpo: ["AVVIO_CAMPAGNA", "SOSPENSIONE_ACCOUNT"] },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={["/amministrazione/audit"]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function parametri(chiamata: Chiamata | undefined): URLSearchParams {
  return new URLSearchParams(chiamata?.ricerca ?? "");
}

function campoAzione(): HTMLSelectElement {
  return screen.getByRole("combobox", { name: "Azione" }) as HTMLSelectElement;
}

function campoAutore(): HTMLElement {
  return screen.getByRole("textbox", { name: "Autore (email)" });
}

function campoDal(): HTMLInputElement {
  return screen.getByLabelText("Dal giorno") as HTMLInputElement;
}

function campoAl(): HTMLInputElement {
  return screen.getByLabelText("Al giorno") as HTMLInputElement;
}

function pulsanteFiltra(): HTMLElement {
  return screen.getByRole("button", { name: "Filtra" });
}

function pulsanteMostraAltre(): HTMLElement {
  return screen.getByRole("button", { name: "Mostra altre" });
}

/** Righe dati della tabella, senza l'intestazione. */
function righeDati(): HTMLElement[] {
  return screen.getAllByRole("row").slice(1);
}

/** Il campo ha un errore visibile: aria-invalid e una descrizione con il messaggio. */
function campoConErrore(elemento: HTMLElement, messaggio: RegExp) {
  expect(elemento).toHaveAttribute("aria-invalid", "true");
  expect(elemento).toHaveAccessibleDescription(messaggio);
}

/** Risposta che il test decide quando vuole: tiene la richiesta in attesa. */
function attesaRisposta() {
  let rispondi: (risposta: RispostaFinta) => void = () => {};
  const attesa = new Promise<RispostaFinta>((risolvi) => {
    rispondi = risolvi;
  });
  return { attesa, rispondi: (risposta: RispostaFinta) => rispondi(risposta) };
}

describe("Registro di audit: elenco e colonne (RF-ADM-03, contratto #16)", () => {
  it("RF-ADM-03, contratto #16: la pagina ha i filtri Azione, Autore, Dal giorno, Al giorno e Filtra, e la tabella con le colonne previste", async () => {
    montaRete([voce(1)]);
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
    expect(campoAzione()).toBeInTheDocument();
    expect(campoAutore()).toBeInTheDocument();
    expect(campoDal()).toBeInTheDocument();
    expect(campoAl()).toBeInTheDocument();
    expect(pulsanteFiltra()).toBeInTheDocument();
    const tabella = await screen.findByRole("table");
    expect(
      within(tabella)
        .getAllByRole("columnheader")
        .map((colonna) => colonna.textContent),
    ).toEqual(["Quando", "Azione", "Autore", "Dettagli"]);
  });

  it("RF-ADM-03, contratto #16: il primo caricamento non invia nessun filtro", async () => {
    const rete = montaRete([voce(1)]);
    montaPagina();

    await screen.findByText("Campagna di prova 1");
    const primo = parametri(rete.di(URL_AUDIT)[0]);
    for (const nome of ["azione", "autore", "dal", "al", "dopo"]) {
      expect(primo.has(nome)).toBe(false);
    }
  });

  it("RF-ADM-03, contratto #16: l'istante è mostrato in formato italiano e nell'ora italiana (10:30 UTC diventa 11:30)", async () => {
    montaRete([voce(1)]);
    montaPagina();

    const riga = (await screen.findByText("Campagna di prova 1")).closest("tr");
    expect(riga).not.toBeNull();
    const quando = within(riga as HTMLElement).getByText(/25\/12\/2026/);
    expect(quando.textContent).toMatch(/11:30/);
    expect(quando.textContent).not.toMatch(/10:30/);
  });

  it("RF-ADM-03, contratto #16: l'azione AVVIO_CAMPAGNA è scritta 'Avvio campagna' e il codice non compare", async () => {
    montaRete([voce(1)]);
    montaPagina();

    const riga = (await screen.findByText("Campagna di prova 1")).closest("tr");
    expect(riga).not.toBeNull();
    expect(within(riga as HTMLElement).getByText("Avvio campagna")).toBeInTheDocument();
    expect(screen.queryByText("AVVIO_CAMPAGNA")).not.toBeInTheDocument();
  });

  it("RF-ADM-03, contratto #16: il filtro Azione ha Tutte come prima scelta, poi le azioni dell'API con Avvio campagna", async () => {
    montaRete([voce(1)]);
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    const opzioni = within(campoAzione()).getAllByRole("option");
    expect(opzioni[0]?.textContent).toBe("Tutte");
    expect(opzioni.map((opzione) => opzione.textContent)).toContain("Avvio campagna");
    expect(opzioni.map((opzione) => opzione.getAttribute("value"))).toContain("AVVIO_CAMPAGNA");
  });

  it("RF-ADM-03, contratto #16: un autore mancante è scritto Nessuno", async () => {
    montaRete([voce(1, { autore: null })]);
    montaPagina();

    const riga = (await screen.findByText("Campagna di prova 1")).closest("tr");
    expect(riga).not.toBeNull();
    expect(within(riga as HTMLElement).getByText("Nessuno")).toBeInTheDocument();
  });

  it("RF-ADM-03, contratto #16: i dettagli sono testo semplice: HTML e tag restano scritti così", async () => {
    const dettagli = "<b>grassetto</b> e <img src=x> nel testo";
    montaRete([voce(1, { dettagli })]);
    montaPagina();

    const cella = await screen.findByText(dettagli);
    expect(cella.textContent).toBe(dettagli);
    expect(cella.querySelector("b, img")).toBeNull();
  });

  it("RF-ADM-03, contratto #16: senza voci compare Nessuna voce con questi filtri.", async () => {
    montaRete([]);
    montaPagina();

    expect(await screen.findByText(SENZA_VOCI)).toBeInTheDocument();
  });
});

describe("Registro di audit: filtri (RF-ADM-03, contratto #16)", () => {
  it("RF-ADM-03, contratto #16: Filtra manda solo i filtri compilati: azione e autore", async () => {
    const rete = montaRete([voce(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.selectOptions(campoAzione(), "Avvio campagna");
    await utente.type(campoAutore(), "amm");
    await utente.click(pulsanteFiltra());

    await screen.findByText("Campagna di prova 1");
    const ultima = parametri(rete.di(URL_AUDIT).at(-1));
    expect(ultima.get("azione")).toBe("AVVIO_CAMPAGNA");
    expect(ultima.get("autore")).toBe("amm");
    expect(ultima.has("dal")).toBe(false);
    expect(ultima.has("al")).toBe(false);
    expect(ultima.has("dopo")).toBe(false);
  });

  it("RF-ADM-03, contratto #16: le date partono come AAAA-MM-GG, e senza autore o azione non vanno nella richiesta", async () => {
    const rete = montaRete([voce(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.type(campoDal(), "2026-12-01");
    await utente.type(campoAl(), "2026-12-31");
    await utente.click(pulsanteFiltra());

    await waitFor(() => expect(rete.di(URL_AUDIT)).toHaveLength(2));
    const ultima = parametri(rete.di(URL_AUDIT).at(-1));
    expect(ultima.get("dal")).toBe("2026-12-01");
    expect(ultima.get("al")).toBe("2026-12-31");
    expect(ultima.has("azione")).toBe(false);
    expect(ultima.has("autore")).toBe(false);
  });

  it("RF-ADM-03, contratto #16: nel filtro autore il % e il _ sono caratteri normali e arrivano così come sono scritti", async () => {
    const rete = montaRete([voce(1)]);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.type(campoAutore(), "50%_off");
    await utente.click(pulsanteFiltra());

    await waitFor(() => expect(rete.di(URL_AUDIT)).toHaveLength(2));
    expect(parametri(rete.di(URL_AUDIT).at(-1)).get("autore")).toBe("50%_off");
  });

  it("RF-ADM-03, RNF-USA-06, contratto #16: una data Al giorno prima di Dal giorno dà un errore accanto a Al giorno (422 campo al)", async () => {
    const messaggio = "La data finale non può essere prima di quella iniziale.";
    montaRete([voce(1)], {
      [URL_AUDIT]: [
        (url) => paginaAudit([voce(1)], url),
        errore(422, "DATI_NON_VALIDI", messaggio, "al"),
      ],
    });
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.type(campoDal(), "2026-12-10");
    await utente.type(campoAl(), "2026-12-01");
    await utente.click(pulsanteFiltra());

    await waitFor(() =>
      campoConErrore(campoAl(), /La data finale non può essere prima di quella iniziale\./),
    );
    expect(campoDal()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("contratto #16: dopo un errore i filtri scritti restano nei campi", async () => {
    montaRete([voce(1)], {
      [URL_AUDIT]: [
        (url) => paginaAudit([voce(1)], url),
        errore(500, "ERRORE_INTERNO", MESSAGGIO_ERRORE),
      ],
    });
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.type(campoAutore(), "amm");
    await utente.type(campoDal(), "2026-12-01");
    await utente.click(pulsanteFiltra());

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(MESSAGGIO_ERRORE)).toBeInTheDocument();
    expect(campoAutore()).toHaveValue("amm");
    expect(campoDal().value).toBe("2026-12-01");
  });

  it("RNF-USA-06, contratto #16: se il caricamento fallisce l'alert dà il messaggio e Riprova richiede di nuovo", async () => {
    const rete = montaRete([voce(1)], {
      [URL_AUDIT]: [
        errore(500, "ERRORE_INTERNO", MESSAGGIO_ERRORE),
        (url) => paginaAudit([voce(1)], url),
      ],
    });
    const utente = userEvent.setup();
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(MESSAGGIO_ERRORE)).toBeInTheDocument();
    await utente.click(within(avviso).getByRole("button", { name: "Riprova" }));

    expect(await screen.findByText("Campagna di prova 1")).toBeInTheDocument();
    expect(rete.di(URL_AUDIT)).toHaveLength(2);
  });

  it("contratto #16: con doppio clic su Filtra il pulsante è disattivato e parte una sola richiesta", async () => {
    const { attesa, rispondi } = attesaRisposta();
    let chiamate = 0;
    const rete = montaRete([voce(1)], {
      [URL_AUDIT]: (url) => {
        chiamate += 1;
        return chiamate === 1 ? paginaAudit([voce(1)], url) : attesa;
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1");

    await utente.dblClick(pulsanteFiltra());

    expect(pulsanteFiltra()).toBeDisabled();
    expect(rete.di(URL_AUDIT)).toHaveLength(2);
    await act(async () => rispondi({ stato: 200, corpo: [voce(1)] }));
    await screen.findByText("Campagna di prova 1");
    expect(rete.di(URL_AUDIT)).toHaveLength(2);
  });

  it("RF-ACC-02, contratto #16: se il registro risponde 401 per sessione scaduta, la pagina porta ad Accedi", async () => {
    montaRete([voce(1)], {
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_AUDIT]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Registro di audit: Mostra altre (RF-ADM-03, contratto #16)", () => {
  it("RF-ADM-03, contratto #16: con 50 voci c'è Mostra altre; con meno di 50 no", async () => {
    montaRete(VOCI_DI_PROVA.slice(0, 3));
    montaPagina();
    await screen.findByText("Campagna di prova 1000");
    expect(screen.queryByRole("button", { name: "Mostra altre" })).not.toBeInTheDocument();
  });

  it("RF-ADM-03, contratto #16: Mostra altre chiede dopo con l'id dell'ultima voce ricevuta e aggiunge le successive", async () => {
    const rete = montaRete(VOCI_DI_PROVA);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1000");
    expect(righeDati()).toHaveLength(50);

    await utente.click(pulsanteMostraAltre());

    await screen.findByText("Campagna di prova 948");
    expect(parametri(rete.di(URL_AUDIT).at(-1)).get("dopo")).toBe(idVoce(951));
    expect(righeDati()).toHaveLength(53);
    expect(screen.getByText("Campagna di prova 1000")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mostra altre" })).not.toBeInTheDocument();
  });

  it("RF-ADM-03, contratto #16: Mostra altre usa i filtri applicati con Filtra, non quelli scritti dopo e non ancora inviati", async () => {
    const rete = montaRete(VOCI_DI_PROVA);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1000");

    await utente.selectOptions(campoAzione(), "Avvio campagna");
    await utente.type(campoAutore(), "amm");
    await utente.click(pulsanteFiltra());
    await screen.findByText("Campagna di prova 1000");

    await utente.clear(campoAutore());
    await utente.type(campoAutore(), "altro");
    await utente.click(pulsanteMostraAltre());

    await screen.findByText("Campagna di prova 948");
    const ultima = parametri(rete.di(URL_AUDIT).at(-1));
    expect(ultima.get("azione")).toBe("AVVIO_CAMPAGNA");
    expect(ultima.get("autore")).toBe("amm");
    expect(ultima.get("dopo")).toBe(idVoce(951));
  });

  it("RF-ADM-03, contratto #16: Filtra riparte dall'inizio: niente dopo, e la lista non si somma alla precedente", async () => {
    const rete = montaRete(VOCI_DI_PROVA);
    const utente = userEvent.setup();
    montaPagina();
    await screen.findByText("Campagna di prova 1000");
    await utente.click(pulsanteMostraAltre());
    await screen.findByText("Campagna di prova 948");

    await utente.click(pulsanteFiltra());

    await waitFor(() => expect(rete.di(URL_AUDIT)).toHaveLength(3));
    expect(parametri(rete.di(URL_AUDIT).at(-1)).has("dopo")).toBe(false);
    await waitFor(() => expect(righeDati()).toHaveLength(50));
    expect(screen.queryByText("Campagna di prova 948")).not.toBeInTheDocument();
  });
});
