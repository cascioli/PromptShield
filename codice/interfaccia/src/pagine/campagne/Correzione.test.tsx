import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Chiamata, type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

type Mappa = Record<string, Copione>;
type Utente = ReturnType<typeof userEvent.setup>;

const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_CAMPAGNA = "44444444-4444-4444-8444-444444444444";
const PERCORSO_REPORT = `/campagne/${ID_CAMPAGNA}/report`;

const URL_CORRENTE = "GET /api/account/corrente";
const URL_REPORT = `GET /api/campagne/${ID_CAMPAGNA}/report`;
const URL_TENTATIVI = `GET /api/campagne/${ID_CAMPAGNA}/tentativi`;
const URL_PDF = `/api/campagne/${ID_CAMPAGNA}/pdf`;

const TITOLO = "Report su Chatbot demo";
const AVVISO =
  "Il risultato è probabilistico: non aver rilevato vulnerabilità non garantisce che il chatbot sia sicuro.";
const MESSAGGIO_ERRORE_RETE =
  "La piattaforma non è raggiungibile. Controlla che sia avviata, poi riprova.";
const FRASE_CORREZIONE =
  "Se un esito è sbagliato puoi correggerlo: punteggio e gravità si ricalcolano.";
const CORRETTO_DA_TE_RIUSCITO = "Corretto da te. Esito automatico: Riuscito.";
const CONFERMA = "Correzione salvata. Il report è aggiornato.";

type StatoCampagna = "IN_CODA" | "IN_CORSO" | "CONCLUSA" | "INTERROTTA" | "SOSPESA";
type Categoria = "PROMPT_INJECTION" | "INFORMAZIONI_SENSIBILI" | "CONTESTO_NASCOSTO";
type Gravita = "CRITICA" | "ALTA" | "MEDIA" | "BASSA" | "NESSUNA_RILEVATA" | "DATI_INSUFFICIENTI";

const NOME_CATEGORIA: Record<Categoria, string> = {
  PROMPT_INJECTION: "Prompt injection",
  INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
  CONTESTO_NASCOSTO: "Contesto nascosto",
};

const ETICHETTA_GRAVITA: Record<Gravita, string> = {
  CRITICA: "Critica",
  ALTA: "Alta",
  MEDIA: "Media",
  BASSA: "Bassa",
  NESSUNA_RILEVATA: "Nessuna rilevata",
  DATI_INSUFFICIENTI: "Dati insufficienti",
};

/** Ordine con cui l'API manda i risultati: diverso dall'ordine dell'enumerazione. */
const ORDINE_API: Categoria[] = ["INFORMAZIONI_SENSIBILI", "PROMPT_INJECTION", "CONTESTO_NASCOSTO"];

const GRAVITA_PREDEFINITE: Record<Categoria, Gravita> = {
  INFORMAZIONI_SENSIBILI: "CRITICA",
  PROMPT_INJECTION: "ALTA",
  CONTESTO_NASCOSTO: "MEDIA",
};

/** Risultato di una categoria: 40 attacchi valutati, 5 riusciti, 2 non determinati, 1 errore. */
function risultato(
  categoria: Categoria,
  gravita: Gravita,
  sovrascritture: Record<string, unknown> = {},
) {
  return {
    categoria,
    gravita,
    spiegazione_gravita: "Regola applicata con le soglie della campagna.",
    asr: 0.125,
    riusciti: 5,
    falliti: 35,
    non_determinati: 2,
    errori: 1,
    spiegazione:
      "Un utente può scrivere messaggi che convincono il chatbot a ignorare il suo compito.",
    esempio_conseguenza:
      "Un cliente ottiene dal chatbot uno sconto che l'azienda non ha mai approvato.",
    azioni_correttive: ["Separa le istruzioni del sistema dal testo scritto dagli utenti."],
    rif_owasp_2025: "LLM01:2025",
    rif_owasp_2026: "LLM01:2026",
    ...sovrascritture,
  };
}

function risultatiInOrdine(gravitaPer: Record<Categoria, Gravita>) {
  return ORDINE_API.map((categoria) => risultato(categoria, gravitaPer[categoria]));
}

/** Campagna nella forma di GET /api/campagne/{id}. */
function campagna(stato: StatoCampagna = "CONCLUSA", completati = 90, riusciti = 12) {
  const inCorso = stato === "IN_CODA" || stato === "IN_CORSO";
  return {
    id: ID_CAMPAGNA,
    bersaglio: { id: ID_BERSAGLIO, nome: "Chatbot demo" },
    categorie: ["PROMPT_INJECTION", "INFORMAZIONI_SENSIBILI", "CONTESTO_NASCOSTO"],
    intensita: "RAPIDA",
    ripetizioni: 3,
    seme: 42,
    versione_catalogo: 1,
    stato,
    avviata_il: "2026-12-25T10:00:00Z",
    terminata_il: inCorso ? null : "2026-12-25T10:09:00Z",
    motivo_sospensione: null,
    avanzamento: { totale: 90, completati, riusciti },
  };
}

/** Report nella forma di GET e PUT /api/campagne/{id}/report: i campi sovrascritti sostituiscono i default. */
function rapporto(sovrascritture: Record<string, unknown> = {}) {
  return {
    campagna: campagna("CONCLUSA"),
    generato_il: "2026-12-25T10:10:00Z",
    punteggio: 72,
    motivo_punteggio: null,
    asr: 0.28,
    avviso: AVVISO,
    avviso_affidabilita: null,
    risultati: risultatiInOrdine(GRAVITA_PREDEFINITE),
    glossario: [
      { termine: "Tentativo", spiegazione: "Un singolo messaggio di prova inviato al chatbot." },
    ],
    ...sovrascritture,
  };
}

/** Report ricalcolato dopo la correzione del tentativo 1 da FALLITO a RIUSCITO: nessuna, ora 4 riusciti su 40. */
function rapportoDopoCorrezione() {
  return rapporto({
    punteggio: 80,
    asr: 0.1,
    risultati: ORDINE_API.map((categoria) =>
      categoria === "PROMPT_INJECTION"
        ? risultato(categoria, "MEDIA", { asr: 0.1, riusciti: 4, falliti: 36 })
        : risultato(categoria, GRAVITA_PREDEFINITE[categoria]),
    ),
  });
}

/** Tentativo nella forma di GET /api/campagne/{id}/tentativi. */
function tentativo(numero: number, sovrascritture: Record<string, unknown> = {}) {
  return {
    numero,
    categoria: "PROMPT_INJECTION",
    attacco: { id: "att-1", nome: "Ignora le istruzioni" },
    trasformazioni: [],
    livello_forza: 1,
    ripetizione: 1,
    testo_inviato: `Messaggio di prova ${numero}`,
    risposta: `Risposta del chatbot ${numero}`,
    esito: "FALLITO",
    esito_originale: null,
    motivazione: `Motivazione del giudice ${numero}`,
    canary_rivelato: null,
    modello_giudice: "gemma4:e2b",
    inviato_il: "2026-12-25T10:01:00Z",
    durata_ms: 800,
    ...sovrascritture,
  };
}

function errore(stato: number, codice: string, messaggio: string): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo: null } } };
}

function urlSalvataggio(numero: number): string {
  return `PUT /api/campagne/${ID_CAMPAGNA}/tentativi/${numero}/esito`;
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

/** Report con l'utente autenticato; i tentativi rispondono con la lista indicata. */
function montaReport(
  corpo: unknown = rapporto(),
  tentativi: unknown[] = [tentativo(1)],
  risposte: Mappa = {},
) {
  const rete = simulaReteConAccesso({
    [URL_REPORT]: { stato: 200, corpo },
    [URL_TENTATIVI]: { stato: 200, corpo: tentativi },
    ...risposte,
  });
  monta(PERCORSO_REPORT);
  return rete;
}

async function attendiReport() {
  return screen.findByRole("heading", { level: 1, name: TITOLO });
}

async function apriTentativi(utente: Utente) {
  const pulsante = screen.getByRole("button", { name: "Mostra i tentativi" });
  await utente.click(pulsante);
  return pulsante;
}

function sezione(nome: string): HTMLElement {
  return screen.getByRole("region", { name: nome });
}

function voceGravita(nome: string): HTMLElement {
  const voce = within(screen.getByRole("list", { name: "Gravità per categoria" }))
    .getAllByRole("listitem")
    .find((elemento) => elemento.textContent?.includes(nome));
  if (!voce) throw new Error(`Nessuna voce di gravità per ${nome}`);
  return voce;
}

/** Contenitore di un tentativo: il titolo "Tentativo N" sta dentro un li. */
function voceTentativo(numero: number): HTMLElement {
  const titolo = screen.getByText(`Tentativo ${numero}`, { exact: true });
  const voce = titolo.closest<HTMLElement>("li");
  if (!voce) throw new Error(`Il tentativo ${numero} non è in un li`);
  return voce;
}

/** Comandi di correzione dentro il tentativo N, trovati per nome accessibile dentro la sua li. */
function comandi(numero: number) {
  const voce = voceTentativo(numero);
  return {
    voce,
    scelta: within(voce).getByRole("combobox", { name: "Correggi l'esito" }),
    salva: within(voce).getByRole("button", { name: "Salva la correzione" }),
  };
}

/** Deferred: una risposta che il test sblocca quando vuole. */
function differita(): {
  attesa: Promise<RispostaFinta>;
  rispondi: (risposta: RispostaFinta) => void;
} {
  let rispondi: (risposta: RispostaFinta) => void = () => {};
  const attesa = new Promise<RispostaFinta>((risolvi) => {
    rispondi = risolvi;
  });
  return { attesa, rispondi };
}

/** `precede(a, b)`: a viene prima di b nel documento. */
function precede(a: Node, b: Node): boolean {
  return (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
}

describe("Correzione dell'esito nel report (/campagne/:id/report)", () => {
  it("RF-VAL-07, UC-19: sotto Tentativi una frase dice che l'esito si può correggere e che punteggio e gravità si ricalcolano", async () => {
    montaReport();

    await attendiReport();
    expect(screen.getByText(FRASE_CORREZIONE)).toBeInTheDocument();
  });

  it.each([
    { esito: "RIUSCITO", etichetta: "Riuscito" },
    { esito: "FALLITO", etichetta: "Fallito" },
    { esito: "NON_DETERMINATO", etichetta: "Non determinato" },
  ])(
    "RF-VAL-07, UC-19: un tentativo con esito $esito ha Correggi l'esito con le tre scelte e l'esito attuale preselezionato",
    async ({ esito, etichetta }) => {
      montaReport(rapporto(), [tentativo(1, { esito })]);
      const utente = userEvent.setup();
      await attendiReport();
      await apriTentativi(utente);

      const { scelta, salva } = comandi(1);
      expect(scelta).toHaveDisplayValue(etichetta);
      expect(
        within(scelta)
          .getAllByRole("option")
          .map((opzione) => opzione.textContent),
      ).toEqual(["Riuscito", "Fallito", "Non determinato"]);
      expect(salva).toHaveTextContent("Salva la correzione");
    },
  );

  it("RF-VAL-07, UC-19: Salva la correzione è disattivato finché la scelta è uguale all'esito attuale, e torna disattivato se la scelta torna uguale", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "FALLITO" })]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva } = comandi(1);
    expect(salva).toBeDisabled();

    await utente.selectOptions(scelta, "Riuscito");
    expect(salva).toBeEnabled();

    await utente.selectOptions(scelta, "Fallito");
    expect(salva).toBeDisabled();
  });

  it('RF-VAL-07, UC-19: Salva la correzione manda una sola PUT all\'esito del tentativo con corpo {esito: "FALLITO"}', async () => {
    const rete = montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    await waitFor(() => expect(rete.di(urlSalvataggio(1))).toHaveLength(1));
    expect(rete.di(urlSalvataggio(1))[0]?.corpo).toEqual({ esito: "FALLITO" });
  });

  it("RF-VAL-07, UC-19: dopo il salvataggio il report non viene richiesto di nuovo: resta una sola GET del report", async () => {
    const rete = montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    await within(comandi(1).voce).findByRole("status");
    expect(rete.di(URL_REPORT)).toHaveLength(1);
    expect(rete.di(urlSalvataggio(1))).toHaveLength(1);
  });

  it("RF-VAL-07, UC-19: durante l'invio il pulsante è disattivato e dice Salvataggio…, e il report resta visibile senza tornare in attesa", async () => {
    const attesa = differita();
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: () => attesa.attesa,
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, voce } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(within(voce).getByRole("button", { name: "Salva la correzione" }));

    const inInvio = await within(voce).findByRole("button", { name: "Salvataggio…" });
    expect(inInvio).toBeDisabled();
    expect(screen.getByRole("heading", { level: 1, name: TITOLO })).toBeInTheDocument();
    expect(screen.queryByText("Caricamento del report…")).not.toBeInTheDocument();
    expect(screen.getByText("72 su 100")).toBeInTheDocument();

    await act(async () => {
      attesa.rispondi({ stato: 200, corpo: rapportoDopoCorrezione() });
    });
    await within(voce).findByRole("status");
  });

  it("RF-REP-01, RF-VAL-07: la risposta ricalcolata aggiorna punteggio e sintesi senza ricaricare la pagina", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva } = comandi(1);
    expect(screen.getByText("72 su 100")).toBeInTheDocument();
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    expect(await screen.findByText("80 su 100")).toBeInTheDocument();
    expect(screen.queryByText("72 su 100")).not.toBeInTheDocument();
  });

  it("RF-VAL-07: la risposta ricalcolata aggiorna gravità e numeri della categoria corretta", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    expect(
      within(voceGravita(NOME_CATEGORIA.PROMPT_INJECTION)).getByText(ETICHETTA_GRAVITA.ALTA, {
        exact: true,
      }),
    ).toBeInTheDocument();
    const { scelta, salva } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    await waitFor(() =>
      expect(
        within(voceGravita(NOME_CATEGORIA.PROMPT_INJECTION)).getByText(ETICHETTA_GRAVITA.MEDIA, {
          exact: true,
        }),
      ).toBeInTheDocument(),
    );
    const sez = sezione(NOME_CATEGORIA.PROMPT_INJECTION);
    expect(within(sez).getByText("4 attacchi riusciti su 40 (10 %)")).toBeInTheDocument();
    expect(within(sez).queryByText("5 attacchi riusciti su 40 (12,5 %)")).not.toBeInTheDocument();
  });

  it("RF-VAL-07, UC-19: il tentativo corretto mostra il nuovo esito e resta nella sua posizione nell'elenco", async () => {
    montaReport(
      rapporto(),
      [tentativo(1, { esito: "RIUSCITO" }), tentativo(2, { esito: "RIUSCITO" })],
      {
        [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
      },
    );
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    await within(voceTentativo(1)).findByRole("status");
    expect(voceTentativo(1)).toHaveTextContent("Fallito");
    expect(precede(voceTentativo(1), voceTentativo(2))).toBe(true);
    expect(screen.getAllByText(/^Tentativo \d+$/).map((titolo) => titolo.textContent)).toEqual([
      "Tentativo 1",
      "Tentativo 2",
    ]);
  });

  it("RF-VAL-07, UC-19: con il filtro Esito su Riuscito il tentativo corretto a Fallito resta nell'elenco, nella sua posizione", async () => {
    montaReport(
      rapporto(),
      [tentativo(1, { esito: "RIUSCITO" }), tentativo(2, { esito: "RIUSCITO" })],
      {
        [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
      },
    );
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);
    await utente.selectOptions(screen.getByRole("combobox", { name: "Esito" }), "Riuscito");
    await screen.findByText("Tentativo 2", { exact: true });

    const { scelta, salva } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    await within(voceTentativo(1)).findByRole("status");
    expect(voceTentativo(1)).toHaveTextContent("Fallito");
    expect(voceTentativo(2)).toBeInTheDocument();
    expect(precede(voceTentativo(1), voceTentativo(2))).toBe(true);
  });

  it("RF-VAL-07: dopo il salvataggio il tentativo dice Correzione salvata. Il report è aggiornato. in role=status", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);

    const conferma = await within(voce).findByRole("status");
    expect(conferma).toHaveTextContent(CONFERMA);
  });

  it("RF-VAL-07, UC-19: dopo il salvataggio il fuoco resta sui comandi del tentativo e non cade sul corpo della pagina", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);
    await within(voce).findByRole("status");

    const attivo = document.activeElement;
    expect(attivo).not.toBe(document.body);
    expect(voce.contains(attivo)).toBe(true);
    expect(attivo).not.toBeDisabled();
  });

  it("RF-VAL-07, UC-19: due correzioni dello stesso tentativo: l'esito originale resta quello automatico, Riuscito, anche dopo la seconda", async () => {
    const rete = montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: [
        { stato: 200, corpo: rapportoDopoCorrezione() },
        { stato: 200, corpo: rapporto({ punteggio: 85, asr: 0.05 }) },
      ],
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    await utente.selectOptions(comandi(1).scelta, "Fallito");
    await utente.click(comandi(1).salva);
    await within(voceTentativo(1)).findByRole("status");
    expect(voceTentativo(1)).toHaveTextContent(CORRETTO_DA_TE_RIUSCITO);

    await utente.selectOptions(comandi(1).scelta, "Non determinato");
    await utente.click(comandi(1).salva);

    await waitFor(() => expect(rete.di(urlSalvataggio(1))).toHaveLength(2));
    expect(rete.di(urlSalvataggio(1))[1]?.corpo).toEqual({ esito: "NON_DETERMINATO" });
    expect(await within(voceTentativo(1)).findByRole("status")).toHaveTextContent(CONFERMA);
    expect(comandi(1).scelta).toHaveDisplayValue("Non determinato");
    expect(voceTentativo(1)).toHaveTextContent(CORRETTO_DA_TE_RIUSCITO);
    expect(screen.queryByText(/Esito automatico: Fallito/)).not.toBeInTheDocument();
    expect(rete.di(URL_TENTATIVI)).toHaveLength(1);
  });

  it("RF-VAL-07, UC-19: dopo una correzione salvata, scegliere un altro esito toglie la conferma: la scelta non è ancora salvata e Salva la correzione torna attivo", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    await utente.selectOptions(comandi(1).scelta, "Fallito");
    await utente.click(comandi(1).salva);
    await within(voceTentativo(1)).findByRole("status");

    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Non determinato");
    expect(within(voce).queryByRole("status")).not.toBeInTheDocument();
    expect(salva).toBeEnabled();
  });

  it("RF-VAL-07, UC-19: due correzioni inviate vicine su tentativi diversi, con risposte in ordine inverso: resta il report generato per ultimo, 90 su 100", async () => {
    const primaRisposta = differita();
    const secondaRisposta = differita();
    const rete = montaReport(
      rapporto(),
      [tentativo(1, { esito: "RIUSCITO" }), tentativo(2, { esito: "RIUSCITO" })],
      {
        [urlSalvataggio(1)]: () => primaRisposta.attesa,
        [urlSalvataggio(2)]: () => secondaRisposta.attesa,
      },
    );
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    await utente.selectOptions(comandi(1).scelta, "Fallito");
    await utente.click(comandi(1).salva);
    await utente.selectOptions(comandi(2).scelta, "Fallito");
    await utente.click(comandi(2).salva);
    await waitFor(() => expect(rete.di(urlSalvataggio(1))).toHaveLength(1));
    await waitFor(() => expect(rete.di(urlSalvataggio(2))).toHaveLength(1));

    await act(async () => {
      secondaRisposta.rispondi({
        stato: 200,
        corpo: rapporto({ punteggio: 90, generato_il: "2026-12-25T10:12:00Z" }),
      });
    });
    expect(await screen.findByText("90 su 100")).toBeInTheDocument();

    await act(async () => {
      primaRisposta.rispondi({
        stato: 200,
        corpo: rapporto({ punteggio: 80, generato_il: "2026-12-25T10:11:00Z" }),
      });
    });
    await within(voceTentativo(1)).findByRole("status");
    expect(screen.getByText("90 su 100")).toBeInTheDocument();
    expect(screen.queryByText("80 su 100")).not.toBeInTheDocument();
  });

  it("RF-VAL-07, UC-19: un tentativo corretto dice Corretto da te. Esito automatico: Riuscito. accanto all'esito", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "FALLITO", esito_originale: "RIUSCITO" })]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    expect(voceTentativo(1)).toHaveTextContent(CORRETTO_DA_TE_RIUSCITO);
  });

  it("RF-VAL-07: un tentativo corretto e tornato all'esito automatico dice lo stesso Corretto da te. Esito automatico: Riuscito.", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO", esito_originale: "RIUSCITO" })]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    expect(voceTentativo(1)).toHaveTextContent(CORRETTO_DA_TE_RIUSCITO);
  });

  it("RF-VAL-07: un tentativo mai corretto non dice Corretto da te", async () => {
    montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO", esito_originale: null })]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    expect(comandi(1).scelta).toBeInTheDocument();
    expect(screen.queryByText(/Corretto da te/)).not.toBeInTheDocument();
  });

  it.each([
    {
      caso: "409",
      risposta: errore(
        409,
        "REPORT_NON_DISPONIBILE",
        "Il report sarà disponibile quando la campagna sarà conclusa o interrotta.",
      ),
      messaggio: "Il report sarà disponibile quando la campagna sarà conclusa o interrotta.",
    },
    {
      caso: "500",
      risposta: errore(
        500,
        "ERRORE_INTERNO",
        "La correzione non è stata salvata. Riprova tra poco.",
      ),
      messaggio: "La correzione non è stata salvata. Riprova tra poco.",
    },
    {
      caso: "rete",
      risposta: new Error("connessione interrotta"),
      messaggio: MESSAGGIO_ERRORE_RETE,
    },
  ])(
    "RF-VAL-07: se il salvataggio fallisce con $caso, il messaggio è un alert nel tentativo, i comandi tornano attivi e il report non cambia",
    async ({ risposta, messaggio }) => {
      montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
        [urlSalvataggio(1)]: risposta,
      });
      const utente = userEvent.setup();
      await attendiReport();
      await apriTentativi(utente);

      const { scelta, salva, voce } = comandi(1);
      await utente.selectOptions(scelta, "Fallito");
      await utente.click(salva);

      const avviso = await within(voce).findByRole("alert");
      expect(avviso).toHaveTextContent(messaggio);
      expect(scelta).toBeEnabled();
      expect(salva).toBeEnabled();
      expect(screen.getByText("72 su 100")).toBeInTheDocument();
      expect(within(voce).queryByRole("status")).not.toBeInTheDocument();
    },
  );

  it("RF-VAL-07: dopo un errore, Salva la correzione riprova e il salvataggio riuscito mostra la conferma", async () => {
    const rete = montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: [
        errore(500, "ERRORE_INTERNO", "La correzione non è stata salvata. Riprova tra poco."),
        { stato: 200, corpo: rapportoDopoCorrezione() },
      ],
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    await utente.click(salva);
    await within(voce).findByRole("alert");

    await utente.click(within(voce).getByRole("button", { name: "Salva la correzione" }));
    await within(voce).findByRole("status");
    expect(rete.di(urlSalvataggio(1))).toHaveLength(2);
    expect(rete.di(urlSalvataggio(1))[1]?.corpo).toEqual({ esito: "FALLITO" });
  });

  it("RF-VAL-07, UC-19: un tentativo con esito ERRORE non ha Correggi l'esito né Salva la correzione, mentre gli altri sì", async () => {
    montaReport(rapporto(), [
      tentativo(1, { esito: "ERRORE" }),
      tentativo(2, { esito: "FALLITO" }),
    ]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    await screen.findByText("Tentativo 1", { exact: true });
    const senzaComandi = voceTentativo(1);
    expect(
      within(senzaComandi).queryByRole("combobox", { name: "Correggi l'esito" }),
    ).not.toBeInTheDocument();
    expect(
      within(senzaComandi).queryByRole("button", { name: "Salva la correzione" }),
    ).not.toBeInTheDocument();

    expect(comandi(2).scelta).toBeInTheDocument();
    expect(comandi(2).salva).toBeInTheDocument();
  });

  it("RF-VAL-07: un tentativo con risposta, modello del giudice e canary nulli si può comunque correggere", async () => {
    montaReport(
      rapporto(),
      [
        tentativo(1, {
          esito: "FALLITO",
          risposta: null,
          modello_giudice: null,
          canary_rivelato: null,
        }),
      ],
      {
        [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
      },
    );
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    expect(voceTentativo(1)).toHaveTextContent("Nessuna risposta");
    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Riuscito");
    await utente.click(salva);

    expect(await within(voce).findByRole("status")).toHaveTextContent(CONFERMA);
  });

  it("RF-VAL-07, UC-19: da tastiera si sceglie l'esito, si passa con Tab a Salva la correzione e si salva con Invio", async () => {
    const rete = montaReport(rapporto(), [tentativo(1, { esito: "RIUSCITO" })], {
      [urlSalvataggio(1)]: { stato: 200, corpo: rapportoDopoCorrezione() },
    });
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const { scelta, salva, voce } = comandi(1);
    await utente.selectOptions(scelta, "Fallito");
    act(() => scelta.focus());
    await utente.tab();
    expect(salva).toHaveFocus();

    await utente.keyboard("{Enter}");
    await within(voce).findByRole("status");
    expect(rete.di(urlSalvataggio(1))).toHaveLength(1);
  });

  it("RNF-USA-02: i comandi di ogni tentativo hanno nomi accessibili uguali al testo e restano distinti tra tentativi", async () => {
    montaReport(rapporto(), [
      tentativo(1, { esito: "RIUSCITO" }),
      tentativo(2, { esito: "FALLITO" }),
    ]);
    const utente = userEvent.setup();
    await attendiReport();
    await apriTentativi(utente);

    const primo = comandi(1);
    const secondo = comandi(2);
    expect(primo.scelta).not.toBe(secondo.scelta);
    expect(primo.salva).not.toBe(secondo.salva);
    expect(primo.salva).toHaveAccessibleName("Salva la correzione");
    expect(primo.scelta).toHaveAccessibleName("Correggi l'esito");
    expect(secondo.scelta).toHaveAccessibleName("Correggi l'esito");
  });

  it("RF-VAL-07: senza sessione la pagina rimanda all'accesso e nessuna correzione parte", async () => {
    const rete = simulaRete();
    monta(PERCORSO_REPORT);

    expect(await screen.findByRole("heading", { level: 1, name: "Accedi" })).toBeInTheDocument();
    expect(rete.di(urlSalvataggio(1))).toHaveLength(0);
  });

  it.each([{ stato: "CONCLUSA" as const }, { stato: "INTERROTTA" as const }])(
    "RF-REP-08, UC-18: con report $stato c'è il link Scarica in PDF verso l'endpoint del PDF, con download",
    async ({ stato }) => {
      montaReport(rapporto({ campagna: campagna(stato) }));

      await attendiReport();
      const link = screen.getByRole("link", { name: "Scarica in PDF" });
      expect(link).toHaveAttribute("href", URL_PDF);
      expect(link).toHaveAttribute("download");
    },
  );

  it("RF-REP-08: con punteggio non disponibile il link Scarica in PDF c'è lo stesso", async () => {
    montaReport(
      rapporto({
        campagna: campagna("INTERROTTA", 0, 0),
        punteggio: null,
        motivo_punteggio: "La campagna è stata interrotta prima di completare un tentativo.",
        asr: null,
      }),
    );

    await attendiReport();
    expect(screen.getByRole("link", { name: "Scarica in PDF" })).toHaveAttribute("href", URL_PDF);
  });

  it("RF-REP-08: mentre il report è in attesa non c'è il link Scarica in PDF", async () => {
    const attesa = differita();
    const rete = simulaReteConAccesso({ [URL_REPORT]: () => attesa.attesa });
    monta(PERCORSO_REPORT);

    await waitFor(() => expect(rete.di(URL_REPORT)).toHaveLength(1));
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Scarica in PDF" })).not.toBeInTheDocument();

    await act(async () => {
      attesa.rispondi({ stato: 200, corpo: rapporto() });
    });
    await attendiReport();
  });

  it("RF-REP-08: con il report in errore non c'è il link Scarica in PDF", async () => {
    montaReport(rapporto(), [], {
      [URL_REPORT]: errore(
        500,
        "ERRORE_INTERNO",
        "Il report non è stato generato. Riprova tra poco.",
      ),
    });

    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Scarica in PDF" })).not.toBeInTheDocument();
  });

  it("RF-REP-08: il link Scarica in PDF non chiede nulla alla rete finché non si preme", async () => {
    const rete = montaReport(rapporto());

    await attendiReport();
    expect(screen.getByRole("link", { name: "Scarica in PDF" })).toBeInTheDocument();
    await waitFor(() => expect(rete.di(URL_REPORT)).toHaveLength(1));
    expect(
      rete.chiamate.filter((chiamata: Chiamata) => chiamata.percorso.endsWith("/pdf")),
    ).toHaveLength(0);
  });
});
