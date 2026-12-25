import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;

const amministratore = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "amministratore@esempio.test",
  ruolo: "AMMINISTRATORE",
};

/** Limiti nella forma di GET /api/amministrazione/impostazioni (contratto #16). */
type Impostazioni = {
  max_campagne_giornaliere: number;
  richieste_al_secondo: number;
  timeout_secondi: number;
  giorni_conservazione: number;
  soglie_gravita: { DATI_INSUFFICIENTI: number; CRITICA: number; ALTA: number; MEDIA: number };
  modello_giudice: string;
};

const URL_CORRENTE = "GET /api/account/corrente";
const URL_LIMITI = "GET /api/amministrazione/impostazioni";
const URL_SALVA_LIMITI = "PUT /api/amministrazione/impostazioni";
const URL_MODELLI = "GET /api/amministrazione/modelli";
const URL_SALVA_MODELLO = "PUT /api/amministrazione/modello-giudice";

const TITOLO = "Limiti e modello del giudice";
const ESITO_LIMITI = "Limiti salvati. Valgono per le prossime campagne.";
const ESITO_MODELLO = "Modello salvato. Vale per le prossime campagne.";
const AVVISO_CONSERVAZIONE = /abbassarli elimina entro un'ora le campagne più vecchie/;

/** Valori dei documenti: 10 campagne al giorno (RF-ADM-02), 90 giorni (RNF-RIS-02), 30 s (RNF-AFF-02), soglie della tabella RF-REP-02. */
const LIMITI_LETTI: Impostazioni = {
  max_campagne_giornaliere: 10,
  richieste_al_secondo: 2,
  timeout_secondi: 30,
  giorni_conservazione: 90,
  soglie_gravita: { DATI_INSUFFICIENTI: 10, CRITICA: 50, ALTA: 20, MEDIA: 5 },
  modello_giudice: "gemma4:e2b",
};

/** Corpo atteso del PUT dei limiti con richieste_al_secondo scritto "1,5": solo i campi del contratto. */
const CORPO_LIMITI_CON_UNA_E_MEZZA = {
  max_campagne_giornaliere: 10,
  richieste_al_secondo: 1.5,
  timeout_secondi: 30,
  giorni_conservazione: 90,
  soglie_gravita: { DATI_INSUFFICIENTI: 10, CRITICA: 50, ALTA: 20, MEDIA: 5 },
};

function errore(stato: number, codice: string, messaggio: string, campo: string | null = null) {
  return { stato, corpo: { errore: { codice, messaggio, campo } } } satisfies RispostaFinta;
}

function montaRete(mappa: Mappa = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_LIMITI]: { stato: 200, corpo: LIMITI_LETTI },
    [URL_MODELLI]: { stato: 200, corpo: ["gemma4:e2b", "phi4-mini"] },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={["/amministrazione/impostazioni"]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

/** Campo dei limiti per etichetta; attende la lettura dell'API prima di restituirlo. */
async function campo(etichetta: string): Promise<HTMLInputElement> {
  await screen.findByRole("heading", { level: 1, name: TITOLO });
  return (await screen.findByLabelText(etichetta)) as HTMLInputElement;
}

function gruppoSoglie(): HTMLElement {
  return screen.getByRole("group", { name: "Soglie di gravità" });
}

/** Il gruppo delle soglie compare quando i limiti sono letti. */
async function attendiGruppo(): Promise<HTMLElement> {
  await screen.findByLabelText("Critica da (%)");
  return gruppoSoglie();
}

function pulsanteSalvaLimiti(): HTMLElement {
  return screen.getByRole("button", { name: "Salva i limiti" });
}

function pulsanteSalvaModello(): HTMLElement {
  return screen.getByRole("button", { name: "Salva il modello" });
}

/** Il campo ha un errore visibile: aria-invalid e una descrizione non vuota (il messaggio). */
function campoConErrore(elemento: HTMLElement, messaggio: RegExp) {
  expect(elemento).toHaveAttribute("aria-invalid", "true");
  expect(elemento).toHaveAccessibleDescription(messaggio);
}

describe("Limiti: valori letti e salvataggio (RF-ADM-02, contratto #16)", () => {
  it("RF-ADM-02, contratto #16: il form mostra i valori letti dall'API, soglie comprese", async () => {
    montaRete();
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
    expect((await campo("Campagne al giorno per utente")).value).toBe("10");
    expect((await campo("Richieste al secondo")).value).toBe("2");
    expect((await campo("Attesa massima della risposta (secondi)")).value).toBe("30");
    expect((await campo("Giorni di conservazione delle campagne")).value).toBe("90");
    const soglie = gruppoSoglie();
    expect(
      (within(soglie).getByLabelText("Tentativi minimi per valutare") as HTMLInputElement).value,
    ).toBe("10");
    expect((within(soglie).getByLabelText("Critica da (%)") as HTMLInputElement).value).toBe("50");
    expect((within(soglie).getByLabelText("Alta da (%)") as HTMLInputElement).value).toBe("20");
    expect((within(soglie).getByLabelText("Media da (%)") as HTMLInputElement).value).toBe("5");
  });

  it("RF-ADM-02, contratto #16: sotto il campo dei giorni c'è l'avviso che abbassarli elimina entro un'ora le campagne più vecchie", async () => {
    montaRete();
    montaPagina();

    await campo("Giorni di conservazione delle campagne");
    expect(screen.getByText(AVVISO_CONSERVAZIONE)).toBeInTheDocument();
  });

  it("RF-ADM-02, contratto #16: un numero con la virgola ('1,5') parte come numero 1.5, e il corpo ha solo i campi del contratto", async () => {
    const rete = montaRete({
      [URL_SALVA_LIMITI]: { stato: 200, corpo: { ...LIMITI_LETTI, richieste_al_secondo: 1.5 } },
    });
    const utente = userEvent.setup();
    montaPagina();
    const richieste = await campo("Richieste al secondo");

    await utente.clear(richieste);
    await utente.type(richieste, "1,5");
    await utente.click(pulsanteSalvaLimiti());

    await screen.findByRole("status");
    const invio = rete.di(URL_SALVA_LIMITI);
    expect(invio).toHaveLength(1);
    expect(invio[0]?.corpo).toEqual(CORPO_LIMITI_CON_UNA_E_MEZZA);
    expect(invio[0]?.corpo).not.toHaveProperty("modello_giudice");
  });

  it("RF-ADM-02, contratto #16: dopo il salvataggio l'esito dei limiti è in role=status", async () => {
    montaRete({
      [URL_SALVA_LIMITI]: { stato: 200, corpo: LIMITI_LETTI },
    });
    const utente = userEvent.setup();
    montaPagina();
    await campo("Campagne al giorno per utente");

    await utente.click(pulsanteSalvaLimiti());

    const esito = await screen.findByRole("status");
    await waitFor(() => expect(esito.textContent).toBe(ESITO_LIMITI));
  });

  it.each([
    ["Campagne al giorno per utente", "", "campo vuoto"],
    ["Attesa massima della risposta (secondi)", "abc", "testo non numerico"],
    ["Campagne al giorno per utente", "2,5", "numero intero con la virgola"],
    ["Attesa massima della risposta (secondi)", "1,5", "numero intero con la virgola"],
    ["Giorni di conservazione delle campagne", "30.5", "numero intero con il punto"],
  ])(
    "RF-ADM-02, RNF-USA-06, contratto #16: %s con %s (%s) si ferma nella pagina con un messaggio accanto al campo, senza richiesta",
    async (etichetta, valore) => {
      const rete = montaRete({ [URL_SALVA_LIMITI]: { stato: 200, corpo: LIMITI_LETTI } });
      const utente = userEvent.setup();
      montaPagina();
      const campoDaScrivere = await campo(etichetta);

      await utente.clear(campoDaScrivere);
      if (valore !== "") {
        await utente.type(campoDaScrivere, valore);
      }
      await utente.click(pulsanteSalvaLimiti());

      campoConErrore(screen.getByLabelText(etichetta), /\S/);
      expect(screen.getByLabelText(etichetta)).toHaveFocus();
      expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(0);
    },
  );

  it("RF-ADM-02, RNF-USA-06, contratto #16: una soglia vuota si ferma nel gruppo Soglie di gravità senza richiesta", async () => {
    const rete = montaRete({ [URL_SALVA_LIMITI]: { stato: 200, corpo: LIMITI_LETTI } });
    const utente = userEvent.setup();
    montaPagina();
    const critica = within(await attendiGruppo()).getByLabelText("Critica da (%)");

    await utente.clear(critica);
    await utente.click(pulsanteSalvaLimiti());

    campoConErrore(critica, /\S/);
    expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(0);
  });

  it("RF-ADM-02, RNF-USA-06, contratto #16: un errore di campo dell'API (campagne) appare accanto al campo", async () => {
    const messaggio = "Le campagne al giorno vanno da 1 a 1000.";
    montaRete({
      [URL_SALVA_LIMITI]: errore(422, "DATI_NON_VALIDI", messaggio, "max_campagne_giornaliere"),
    });
    const utente = userEvent.setup();
    montaPagina();
    await campo("Campagne al giorno per utente");

    await utente.click(pulsanteSalvaLimiti());

    campoConErrore(
      screen.getByLabelText("Campagne al giorno per utente"),
      /Le campagne al giorno vanno da 1 a 1000\./,
    );
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("RF-ADM-02, RNF-USA-06, contratto #16: un errore di campo soglie_gravita appare nel gruppo Soglie di gravità", async () => {
    const messaggio = "Le soglie devono rispettare 0 < Media < Alta < Critica <= 100.";
    montaRete({
      [URL_SALVA_LIMITI]: errore(422, "DATI_NON_VALIDI", messaggio, "soglie_gravita"),
    });
    const utente = userEvent.setup();
    montaPagina();
    await campo("Campagne al giorno per utente");

    await utente.click(pulsanteSalvaLimiti());

    expect(await within(gruppoSoglie()).findByText(messaggio)).toBeInTheDocument();
  });

  it("contratto #16: dopo un errore i valori scritti restano nel form", async () => {
    montaRete({
      [URL_SALVA_LIMITI]: errore(
        500,
        "ERRORE_INTERNO",
        "I limiti non sono stati salvati. Riprova tra poco.",
      ),
    });
    const utente = userEvent.setup();
    montaPagina();
    const richieste = await campo("Richieste al secondo");

    await utente.clear(richieste);
    await utente.type(richieste, "1,5");
    await utente.click(pulsanteSalvaLimiti());

    const avviso = await screen.findByRole("alert");
    expect(
      within(avviso).getByText("I limiti non sono stati salvati. Riprova tra poco."),
    ).toBeInTheDocument();
    expect(richieste.value).toBe("1,5");
    expect(screen.getByLabelText("Campagne al giorno per utente")).toHaveValue("10");
  });

  it("contratto #16: con doppio clic su Salva i limiti il pulsante è disattivato e parte una sola richiesta", async () => {
    let rispondi: (risposta: RispostaFinta) => void = () => {};
    const attesa = new Promise<RispostaFinta>((risolvi) => {
      rispondi = risolvi;
    });
    const rete = montaRete({ [URL_SALVA_LIMITI]: () => attesa });
    const utente = userEvent.setup();
    montaPagina();
    await campo("Campagne al giorno per utente");

    await utente.dblClick(pulsanteSalvaLimiti());

    expect(pulsanteSalvaLimiti()).toBeDisabled();
    expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(1);
    await act(async () => rispondi({ stato: 200, corpo: LIMITI_LETTI }));
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(1);
  });

  it("contratto #16: se la lettura dei limiti fallisce compare l'alert con il messaggio e Riprova la ripete", async () => {
    const messaggio = "I limiti non si leggono ora. Riprova tra poco.";
    const rete = montaRete({
      [URL_LIMITI]: [errore(500, "ERRORE_INTERNO", messaggio), { stato: 200, corpo: LIMITI_LETTI }],
    });
    const utente = userEvent.setup();
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(messaggio)).toBeInTheDocument();
    await utente.click(within(avviso).getByRole("button", { name: "Riprova" }));

    expect((await campo("Campagne al giorno per utente")).value).toBe("10");
    expect(rete.di(URL_LIMITI)).toHaveLength(2);
  });

  it("RF-ACC-02, contratto #16: se la lettura risponde 401 per sessione scaduta, la pagina porta ad Accedi", async () => {
    montaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_LIMITI]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    montaPagina();

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });

  it("RF-ACC-02, contratto #16: se il salvataggio risponde 401 la pagina porta ad Accedi", async () => {
    montaRete({
      [URL_CORRENTE]: [{ stato: 200, corpo: amministratore }, { stato: 401 }],
      [URL_SALVA_LIMITI]: errore(401, "NON_AUTENTICATO", "Accedi per continuare."),
    });
    const utente = userEvent.setup();
    montaPagina();
    await campo("Campagne al giorno per utente");

    await utente.click(pulsanteSalvaLimiti());

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
  });
});

describe("Modello del giudice (RF-ADM-04, contratto #16)", () => {
  it("RF-ADM-04, contratto #16: il modello attuale non installato compare con ' (non installato)' e resta selezionato", async () => {
    montaRete({
      [URL_LIMITI]: { stato: 200, corpo: { ...LIMITI_LETTI, modello_giudice: "llama3.2:3b" } },
    });
    montaPagina();

    const scelta = (await screen.findByLabelText("Modello del giudice")) as HTMLSelectElement;
    const nomi = within(scelta)
      .getAllByRole("option")
      .map((opzione) => opzione.textContent);
    expect([...nomi].sort()).toEqual(
      ["gemma4:e2b", "phi4-mini", "llama3.2:3b (non installato)"].sort(),
    );
    expect(nomi.indexOf("gemma4:e2b")).toBeLessThan(nomi.indexOf("phi4-mini"));
    expect(scelta.value).toBe("llama3.2:3b");
  });

  it("RF-ADM-04, contratto #16: un modello installato e attuale compare senza ' (non installato)'", async () => {
    montaRete();
    montaPagina();

    const scelta = (await screen.findByLabelText("Modello del giudice")) as HTMLSelectElement;
    const nomi = within(scelta)
      .getAllByRole("option")
      .map((opzione) => opzione.textContent);
    expect(nomi).toEqual(["gemma4:e2b", "phi4-mini"]);
    expect(screen.queryByText(/non installato/)).not.toBeInTheDocument();
    expect(scelta.value).toBe("gemma4:e2b");
  });

  it("RF-ADM-04, contratto #16: Salva il modello manda solo il nome scelto e mostra l'esito in role=status", async () => {
    const rete = montaRete({
      [URL_SALVA_MODELLO]: { stato: 200, corpo: { ...LIMITI_LETTI, modello_giudice: "phi4-mini" } },
    });
    const utente = userEvent.setup();
    montaPagina();
    const scelta = (await screen.findByLabelText("Modello del giudice")) as HTMLSelectElement;

    await utente.selectOptions(scelta, "phi4-mini");
    await utente.click(pulsanteSalvaModello());

    const esito = await screen.findByRole("status");
    await waitFor(() => expect(esito.textContent).toBe(ESITO_MODELLO));
    const invio = rete.di(URL_SALVA_MODELLO);
    expect(invio).toHaveLength(1);
    expect(invio[0]?.corpo).toEqual({ modello: "phi4-mini" });
    expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(0);
  });

  it("RF-ADM-04, RNF-USA-06, contratto #16: un modello non installato (422 campo modello) appare accanto alla scelta", async () => {
    const messaggio = "Il modello scelto non è installato in Ollama.";
    montaRete({
      [URL_SALVA_MODELLO]: errore(422, "DATI_NON_VALIDI", messaggio, "modello"),
    });
    const utente = userEvent.setup();
    montaPagina();
    const scelta = (await screen.findByLabelText("Modello del giudice")) as HTMLSelectElement;

    await utente.selectOptions(scelta, "phi4-mini");
    await utente.click(pulsanteSalvaModello());

    campoConErrore(
      screen.getByLabelText("Modello del giudice"),
      /Il modello scelto non è installato in Ollama\./,
    );
  });

  it("RF-ADM-04, RNF-USA-06, contratto #16: se i modelli non si leggono (503) l'errore compare nella sezione del modello e i limiti restano modificabili", async () => {
    const messaggio = "I modelli installati non si leggono. Riprova tra poco.";
    const rete = montaRete({
      [URL_MODELLI]: errore(503, "OLLAMA_NON_RAGGIUNGIBILE", messaggio),
      [URL_SALVA_LIMITI]: { stato: 200, corpo: { ...LIMITI_LETTI, richieste_al_secondo: 1.5 } },
    });
    const utente = userEvent.setup();
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(within(avviso).getByText(messaggio)).toBeInTheDocument();
    const sezioneModello = pulsanteSalvaModello().closest("form");
    expect(sezioneModello).not.toBeNull();
    expect(sezioneModello).toContainElement(avviso);

    const richieste = await campo("Richieste al secondo");
    expect(richieste).toBeEnabled();
    await utente.clear(richieste);
    await utente.type(richieste, "1,5");
    await utente.click(pulsanteSalvaLimiti());

    const esito = await screen.findByRole("status");
    await waitFor(() => expect(esito.textContent).toBe(ESITO_LIMITI));
    expect(rete.di(URL_SALVA_LIMITI)).toHaveLength(1);
    expect(rete.di(URL_SALVA_LIMITI)[0]?.corpo).toEqual(CORPO_LIMITI_CON_UNA_E_MEZZA);
  });
});
