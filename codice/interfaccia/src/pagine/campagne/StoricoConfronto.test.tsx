import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;
type StatoCampagna = "IN_CODA" | "IN_CORSO" | "CONCLUSA" | "INTERROTTA" | "SOSPESA";

const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_PIU_RECENTE = "44444444-4444-4444-8444-444444444401";
const ID_SECONDA = "44444444-4444-4444-8444-444444444402";
const ID_TERZA = "44444444-4444-4444-8444-444444444403";
const ID_SOSPESA = "44444444-4444-4444-8444-444444444404";
const ID_IN_CORSO = "44444444-4444-4444-8444-444444444405";

const PERCORSO = `/bersagli/${ID_BERSAGLIO}/campagne`;
const URL_CORRENTE = "GET /api/account/corrente";
const URL_STORICO = "GET /api/campagne";
const URL_CONFRONTO_PIU_RECENTE = `GET /api/campagne/${ID_PIU_RECENTE}/confronto`;

const TITOLO_SCELTA = "Confronta due campagne";
const ETICHETTA_PRIMA = "Prima campagna";
const ETICHETTA_SECONDA = "Seconda campagna";
const NOME_PULSANTE = "Confronta";
const SCEGLI_DIVERSE = "Scegli due campagne diverse.";

/** Le 10:00 di un giorno di dicembre 2026 nel fuso della macchina, che è quello mostrato. */
function alleDieci(giorno: number): string {
  return new Date(2026, 11, giorno, 10).toISOString();
}

/** Voce di GET /api/campagne?bersaglio={id}. */
function voce(id: string, stato: StatoCampagna, punteggio: number | null, avviataIl: string) {
  return {
    id,
    avviata_il: avviataIl,
    categorie: ["PROMPT_INJECTION", "CONTESTO_NASCOSTO"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    stato,
    punteggio,
  };
}

/** Storico con tre campagne con report, una sospesa e una in corso, in ordine di API non cronologico. */
function storicoCompleto() {
  return [
    voce(ID_TERZA, "CONCLUSA", 48, alleDieci(20)),
    voce(ID_SOSPESA, "SOSPESA", null, alleDieci(26)),
    voce(ID_PIU_RECENTE, "CONCLUSA", 52, alleDieci(25)),
    voce(ID_IN_CORSO, "IN_CORSO", null, alleDieci(27)),
    voce(ID_SECONDA, "INTERROTTA", null, alleDieci(24)),
  ];
}

function storico(campagne: unknown[]): RispostaFinta {
  return { stato: 200, corpo: { bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" }, campagne } };
}

/** Confronto minimo: basta a far apparire la pagina quando il test naviga verso di lei. */
function confrontoMinimo(): RispostaFinta {
  const dettaglio = (id: string, avviataIl: string) => ({
    id,
    bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
    categorie: ["PROMPT_INJECTION"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    seme: 42,
    versione_catalogo: 1,
    stato: "CONCLUSA",
    avviata_il: avviataIl,
    terminata_il: avviataIl,
    motivo_sospensione: null,
    avanzamento: { totale: 90, completati: 90, riusciti: 12 },
  });
  return {
    stato: 200,
    corpo: {
      prima: dettaglio(ID_SECONDA, alleDieci(24)),
      dopo: dettaglio(ID_PIU_RECENTE, alleDieci(25)),
      stesso_catalogo: true,
      stessa_configurazione: true,
      asr: { prima: 0.2, dopo: 0.1, variazione: -0.1 },
      punteggio: { prima: 48, dopo: 52, variazione: 4 },
      categorie: [],
    },
  };
}

/** Rete con l'utente autenticato: senza sessione la pagina rimanda all'accesso. */
function simulaReteConAccesso(mappa: Mappa) {
  return simulaRete({
    [URL_CORRENTE]: {
      stato: 200,
      corpo: { id: "1", email: "utente@esempio.test", ruolo: "UTENTE" },
    },
    ...mappa,
  });
}

function monta(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function montaStorico(campagne: unknown[] = storicoCompleto(), risposte: Mappa = {}) {
  const rete = simulaReteConAccesso({
    [URL_STORICO]: storico(campagne),
    [URL_CONFRONTO_PIU_RECENTE]: confrontoMinimo(),
    [`GET /api/campagne/${ID_SECONDA}/confronto`]: confrontoMinimo(),
    ...risposte,
  });
  monta(PERCORSO);
  return rete;
}

async function attendiStorico() {
  return screen.findByRole("heading", { level: 1, name: "Storico di Chatbot demo" });
}

function sceltaPrima(): HTMLSelectElement {
  return screen.getByRole("combobox", { name: ETICHETTA_PRIMA }) as HTMLSelectElement;
}

function sceltaSeconda(): HTMLSelectElement {
  return screen.getByRole("combobox", { name: ETICHETTA_SECONDA }) as HTMLSelectElement;
}

function testiOpzioni(scelta: HTMLElement): (string | null)[] {
  return within(scelta)
    .getAllByRole("option")
    .map((opzione) => opzione.textContent);
}

describe("Scelta delle due campagne nello storico (/bersagli/:id/campagne)", () => {
  it("RF-REP-09, UC-20: con almeno due campagne con report c'è il titolo Confronta due campagne con i due elenchi", async () => {
    montaStorico();

    await attendiStorico();
    expect(screen.getByRole("heading", { level: 2, name: TITOLO_SCELTA })).toBeInTheDocument();
    expect(sceltaPrima()).toBeInTheDocument();
    expect(sceltaSeconda()).toBeInTheDocument();
    expect(screen.getByRole("button", { name: NOME_PULSANTE })).toBeInTheDocument();
  });

  it("RF-REP-09: negli elenchi ci sono solo le campagne con report (conclusa o interrotta), dalla più recente", async () => {
    montaStorico();

    await attendiStorico();
    expect(testiOpzioni(sceltaPrima())).toEqual([
      "25/12/26, 10:00, Conclusa, 52 su 100",
      "24/12/26, 10:00, Interrotta, punteggio non disponibile",
      "20/12/26, 10:00, Conclusa, 48 su 100",
    ]);
    expect(testiOpzioni(sceltaSeconda())).toEqual(testiOpzioni(sceltaPrima()));
  });

  it("RF-REP-09: le campagne sospese o in corso non compaiono negli elenchi", async () => {
    montaStorico();

    await attendiStorico();
    const testi = testiOpzioni(sceltaPrima()).join("\n");
    expect(testi).not.toContain("26/12/26");
    expect(testi).not.toContain("27/12/26");
    expect(testiOpzioni(sceltaPrima())).toHaveLength(3);
  });

  it("RF-REP-09: preselezionate sono la seconda più recente come prima e la più recente come seconda", async () => {
    montaStorico();

    await attendiStorico();
    expect(sceltaPrima()).toHaveValue(ID_SECONDA);
    expect(sceltaSeconda()).toHaveValue(ID_PIU_RECENTE);
  });

  it("RF-REP-09, UC-20: Confronta porta al confronto con la prima campagna nel percorso e la seconda in con", async () => {
    const rete = montaStorico();
    const utente = userEvent.setup();
    await attendiStorico();

    await utente.click(screen.getByRole("button", { name: NOME_PULSANTE }));

    await screen.findByRole("heading", {
      level: 1,
      name: "Confronto di due campagne su Chatbot demo",
    });
    const chiamata = rete.di(`GET /api/campagne/${ID_SECONDA}/confronto`)[0];
    expect(chiamata).toBeDefined();
    expect(new URLSearchParams(chiamata?.ricerca).get("con")).toBe(ID_PIU_RECENTE);
  });

  it.each([
    {
      nome: "senza campagne con report",
      campagne: [voce(ID_SOSPESA, "SOSPESA", null, alleDieci(26))],
    },
    {
      nome: "con una sola campagna con report",
      campagne: [
        voce(ID_PIU_RECENTE, "CONCLUSA", 52, alleDieci(25)),
        voce(ID_IN_CORSO, "IN_CORSO", null, alleDieci(27)),
      ],
    },
  ])("RF-REP-09: $nome non c'è la sezione di scelta", async ({ campagne }) => {
    montaStorico(campagne);

    await attendiStorico();
    // Ancora: lo storico mostra tutte le sue voci, così l'assenza della scelta è verificata su una pagina piena
    expect(
      within(screen.getByRole("list", { name: "Campagne" })).getAllByRole("listitem"),
    ).toHaveLength(campagne.length);
    expect(
      screen.queryByRole("heading", { level: 2, name: TITOLO_SCELTA }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: ETICHETTA_PRIMA })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: NOME_PULSANTE })).not.toBeInTheDocument();
  });

  it("RF-REP-09: con la stessa campagna nei due elenchi il secondo è segnato non valido, con la descrizione Scegli due campagne diverse.", async () => {
    montaStorico();
    const utente = userEvent.setup();
    await attendiStorico();

    await utente.selectOptions(sceltaSeconda(), ID_SECONDA);
    await utente.selectOptions(sceltaPrima(), ID_SECONDA);

    const seconda = sceltaSeconda();
    expect(seconda).toHaveAttribute("aria-invalid", "true");
    expect(seconda).toHaveAccessibleDescription(expect.stringContaining(SCEGLI_DIVERSE));
  });

  it("RF-REP-09: con la stessa campagna nei due elenchi Confronta non porta al confronto", async () => {
    const rete = montaStorico();
    const utente = userEvent.setup();
    await attendiStorico();

    await utente.selectOptions(sceltaSeconda(), ID_SECONDA);
    await utente.selectOptions(sceltaPrima(), ID_SECONDA);
    await utente.click(screen.getByRole("button", { name: NOME_PULSANTE }));

    expect(rete.di(`GET /api/campagne/${ID_SECONDA}/confronto`)).toHaveLength(0);
    expect(
      screen.getByRole("heading", { level: 1, name: "Storico di Chatbot demo" }),
    ).toBeInTheDocument();
  });

  it("RF-REP-09: scegliendo due campagne diverse il secondo elenco non è più segnato e Confronta naviga", async () => {
    const rete = montaStorico();
    const utente = userEvent.setup();
    await attendiStorico();

    await utente.selectOptions(sceltaSeconda(), ID_SECONDA);
    await utente.selectOptions(sceltaPrima(), ID_SECONDA);
    await utente.selectOptions(sceltaPrima(), ID_PIU_RECENTE);

    expect(sceltaSeconda()).not.toHaveAttribute("aria-invalid", "true");
    await utente.click(screen.getByRole("button", { name: NOME_PULSANTE }));
    await screen.findByRole("heading", {
      level: 1,
      name: "Confronto di due campagne su Chatbot demo",
    });
    expect(rete.di(`GET /api/campagne/${ID_PIU_RECENTE}/confronto`)).toHaveLength(1);
  });

  it("RNF-USA-02: da tastiera si passa da Prima campagna a Seconda campagna e a Confronta, e Invio avvia il confronto", async () => {
    const rete = montaStorico();
    const utente = userEvent.setup();
    await attendiStorico();

    sceltaPrima().focus();
    await utente.tab();
    expect(sceltaSeconda()).toHaveFocus();
    await utente.tab();
    expect(screen.getByRole("button", { name: NOME_PULSANTE })).toHaveFocus();

    await utente.keyboard("{Enter}");
    await screen.findByRole("heading", {
      level: 1,
      name: "Confronto di due campagne su Chatbot demo",
    });
    expect(rete.di(`GET /api/campagne/${ID_SECONDA}/confronto`)).toHaveLength(1);
  });

  it("RNF-USA-02: i nomi accessibili sono Prima campagna, Seconda campagna e Confronta, e il titolo h2 è Confronta due campagne", async () => {
    montaStorico();

    await attendiStorico();
    expect(sceltaPrima()).toHaveAccessibleName(ETICHETTA_PRIMA);
    expect(sceltaSeconda()).toHaveAccessibleName(ETICHETTA_SECONDA);
    expect(screen.getByRole("button", { name: NOME_PULSANTE })).toHaveAccessibleName(NOME_PULSANTE);
    expect(screen.getByRole("heading", { level: 2, name: TITOLO_SCELTA })).toBeInTheDocument();
  });

  it("RF-ACC-02: senza sessione lo storico rimanda all'accesso e non mostra la scelta", async () => {
    const rete = simulaRete();
    monta(PERCORSO);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(rete.di(URL_STORICO)).toHaveLength(0);
    expect(
      screen.queryByRole("heading", { level: 2, name: TITOLO_SCELTA }),
    ).not.toBeInTheDocument();
  });
});
