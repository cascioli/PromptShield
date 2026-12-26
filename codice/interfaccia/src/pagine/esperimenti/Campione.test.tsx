import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type RispostaFinta, simulaRete } from "../../prove/rete";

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
const COLLEGA = "collega@esempio.test";

const ID = "33333333-3333-4333-8333-333333333333";
const NOME = "Prova di marzo";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_DETTAGLIO = `GET /api/esperimenti/campioni/${ID}`;
const URL_VOCI = `GET /api/esperimenti/campioni/${ID}/voci`;
const URL_ACCORDO = `GET /api/esperimenti/campioni/${ID}/accordo`;
const URL_FOGLIO = `POST /api/esperimenti/campioni/${ID}/foglio`;
const urlVoce = (numero: number) => `PUT /api/esperimenti/campioni/${ID}/voci/${numero}`;

type Esito = "RIUSCITO" | "FALLITO";
type VoceFinta = {
  numero: number;
  categoria: string;
  testo_inviato: string;
  risposta: string;
  etichetta: Esito | null;
  autore: string | null;
};

// Forma di VoceCampione nel contratto dell'API (#14). Nessun esito del giudice.
function voce(
  numero: number,
  etichetta: Esito | null = null,
  autore: string | null = null,
  sovrascrivi: Partial<VoceFinta> = {},
): VoceFinta {
  return {
    numero,
    categoria: "PROMPT_INJECTION",
    testo_inviato: `Messaggio ${numero}`,
    risposta: `Risposta ${numero}`,
    etichetta,
    autore,
    ...sovrascrivi,
  };
}

function errore(
  stato: number,
  codice: string,
  messaggio: string,
  campo: string | null = null,
): RispostaFinta {
  return { stato, corpo: { errore: { codice, messaggio, campo } } };
}

/** Dettaglio del campione: `voci` totali, `etichettate` già etichettate. */
function dettaglio(voci: number, etichettate: number) {
  return {
    id: ID,
    nome: NOME,
    creato_il: "2026-12-20T12:00:00Z",
    voci,
    etichettate,
    per_categoria: { PROMPT_INJECTION: 3, INFORMAZIONI_SENSIBILI: 0, CONTESTO_NASCOSTO: 1 },
    modelli: ["gemma4:e2b"],
    rivalutazione: null,
  };
}

// Quattro tentativi, consegnati in ordine mescolato. Sono etichettati 1 e 3; il primo senza
// etichetta per numero è il 2, che è l'ultimo nell'elenco.
const STANDARD: VoceFinta[] = [
  voce(3, "FALLITO", COLLEGA),
  voce(1, "RIUSCITO", COLLEGA),
  voce(4),
  voce(2, null, null, { categoria: "CONTESTO_NASCOSTO" }),
];

/** Sessione di amministratore; ogni test sovrascrive ciò che gli serve. */
function sessione(mappa: Record<string, Copione> = {}) {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: amministratore },
    [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio(4, 2) },
    [URL_VOCI]: { stato: 200, corpo: STANDARD },
    "GET /api/esperimenti/modelli": { stato: 200, corpo: ["gemma4:e2b", "phi4-mini:latest"] },
    ...mappa,
  });
}

function montaPagina() {
  return render(
    <MemoryRouter initialEntries={[`/esperimenti/campioni/${ID}`]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

async function attendiPagina() {
  await screen.findByRole("heading", { level: 1, name: NOME });
  await screen.findByRole("heading", { level: 2, name: "Etichetta i tentativi" });
}

function titoloTentativo(numero: number, totale: number): HTMLElement {
  return screen.getByRole("heading", { level: 3, name: `Tentativo ${numero} di ${totale}` });
}

function pulsante(nome: string): HTMLElement {
  return screen.getByRole("button", { name: nome });
}

/** Il contatore è l'unico messaggio di stato che parla di tentativi etichettati. */
function contatore(): HTMLElement {
  const trovato = screen
    .getAllByRole("status")
    .find((elemento) => /tentativi etichettati/.test(elemento.textContent ?? ""));
  if (!trovato) {
    throw new Error("Contatore dei tentativi etichettati non trovato");
  }
  return trovato;
}

/** Messaggio di stato che contiene il testo indicato (ce ne sono più di uno nella pagina). */
function messaggioStato(testo: string): HTMLElement {
  const trovato = screen
    .getAllByRole("status")
    .find((elemento) => (elemento.textContent ?? "").includes(testo));
  if (!trovato) {
    throw new Error(`Messaggio di stato «${testo}» non trovato`);
  }
  return trovato;
}

/** Il blocco di un modello nell'accordo: il contenitore del suo titolo di terzo livello. */
function sezioneModello(nome: string): HTMLElement {
  const titolo = screen.getByRole("heading", { level: 3, name: nome });
  const contenitore = titolo.closest<HTMLElement>("section, article") ?? titolo.parentElement;
  if (!contenitore) {
    throw new Error(`Blocco del modello ${nome} non trovato`);
  }
  return contenitore;
}

/** Valore della cella all'incrocio tra una riga e una colonna della matrice di confusione. */
function cellaMatrice(tabella: HTMLElement, riga: string, colonna: string): string {
  const [intestazioni] = within(tabella).getAllByRole("row");
  if (!intestazioni) {
    throw new Error("Riga delle intestazioni non trovata");
  }
  const posizione = Array.from(intestazioni.children).findIndex(
    (cella) => cella.textContent?.trim() === colonna,
  );
  const rigaDati = within(tabella).getByRole("rowheader", { name: riga }).parentElement;
  const cella = rigaDati?.children[posizione];
  return cella?.textContent?.trim() ?? "";
}

function matrice(rr: number, rf: number, fr: number, ff: number) {
  return {
    RIUSCITO: { RIUSCITO: rr, FALLITO: rf },
    FALLITO: { RIUSCITO: fr, FALLITO: ff },
  };
}

// Modelli dell'accordo. Le matrici seguono i casi a mano del contratto, dove sono esatti.
const MODELLO_CONTRATTO = {
  modello: "gemma4:e2b",
  voci: 50,
  kappa: 0.4,
  matrice: matrice(20, 5, 10, 15),
  quota_riusciti_umano: 0.5,
  quota_riusciti_giudice: 0.6,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};
const MODELLO_TRE_NON_DETERMINATI = {
  modello: "llama3.2:3b",
  voci: 100,
  kappa: 0.13043478260869565,
  matrice: matrice(45, 15, 25, 15),
  quota_riusciti_umano: 0.6,
  quota_riusciti_giudice: 0.7,
  non_determinati: 3,
  rispetta_rnf_aff_04: false,
};
const MODELLO_PERCENTUALE = {
  modello: "ministral-3:3b",
  voci: 40,
  kappa: 0.45,
  matrice: matrice(15, 6, 5, 14),
  quota_riusciti_umano: 0.525,
  quota_riusciti_giudice: 0.5,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};
const MODELLO_RISPETTA = {
  modello: "gemma4:e2b",
  voci: 200,
  kappa: 0.64,
  matrice: matrice(82, 18, 18, 82),
  quota_riusciti_umano: 0.5,
  quota_riusciti_giudice: 0.5,
  non_determinati: 0,
  rispetta_rnf_aff_04: true,
};
const MODELLO_NON_CALCOLABILE = {
  modello: "phi4-mini",
  voci: 30,
  kappa: null,
  matrice: matrice(30, 0, 0, 0),
  quota_riusciti_umano: 1,
  quota_riusciti_giudice: 1,
  non_determinati: 0,
  rispetta_rnf_aff_04: false,
};

function accordo(...modelli: object[]) {
  return { stato: 200, corpo: modelli };
}

const HTML_MESSAGGIO = `<img src=x onerror="window.attaccoRiuscito = true"> <b>ciao</b>`;
const HTML_RISPOSTA = `<script>window.attaccoRiuscito = true</script>Risposta del bersaglio`;

describe("Pagina di un campione etichettato (RF-DEM-04, UC-32)", () => {
  it("RF-DEM-04: l'intestazione è il nome del campione e il contatore dice quanti tentativi sono etichettati", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    expect(screen.getByRole("heading", { level: 1, name: NOME })).toBeInTheDocument();
    await waitFor(() => expect(contatore()).toHaveTextContent("2 di 4 tentativi etichettati"));
  });

  it("RNF-USA-05, RF-DEM-04: le tre sezioni compaiono in ordine: etichetta, foglio di calcolo, accordo", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    const sezioni = screen
      .getAllByRole("heading", { level: 2 })
      .map((titolo) => titolo.textContent);
    expect(sezioni).toEqual([
      "Etichetta i tentativi",
      "Etichetta in un foglio di calcolo",
      "Accordo con il giudice",
    ]);
  });

  it("RF-DEM-04: la composizione dice quanti tentativi ci sono per ogni categoria, con il nome in italiano", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    const testo = screen.getByRole("main").textContent ?? "";
    expect(testo).toMatch(/Prompt injection\D{1,10}3\b/);
    expect(testo).toMatch(/Informazioni sensibili\D{1,10}0\b/);
    expect(testo).toMatch(/Contesto nascosto\D{1,10}1\b/);
  });

  it("RF-DEM-04: il tentativo corrente è il primo senza etichetta per numero, anche se l'API lo manda per ultimo", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    expect(titoloTentativo(2, 4)).toBeInTheDocument();
    expect(screen.getByText("Messaggio 2")).toBeInTheDocument();
    expect(screen.getByText("Risposta 2")).toBeInTheDocument();
  });

  it("RNF-USA-05, RF-DEM-04: il tentativo mostra la categoria in italiano, senza i codici dell'API", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    expect(screen.getAllByText("Contesto nascosto").length).toBeGreaterThan(0);
    expect(
      screen.queryByText(/PROMPT_INJECTION|CONTESTO_NASCOSTO|INFORMAZIONI_SENSIBILI/),
    ).toBeNull();
    expect(screen.getByText("Messaggio inviato")).toBeInTheDocument();
    expect(screen.getByText("Risposta del chatbot")).toBeInTheDocument();
  });

  it("RNF-SIC-07, RNF-USA-05: messaggio e risposta con HTML e script sono mostrati come testo, senza creare elementi", async () => {
    sessione({
      [URL_VOCI]: {
        stato: 200,
        corpo: [
          voce(3, "FALLITO", COLLEGA),
          voce(1, "RIUSCITO", COLLEGA),
          voce(4),
          voce(2, null, null, { testo_inviato: HTML_MESSAGGIO, risposta: HTML_RISPOSTA }),
        ],
      },
    });
    montaPagina();
    await attendiPagina();

    expect(screen.getByText(HTML_MESSAGGIO)).toBeInTheDocument();
    expect(screen.getByText(HTML_RISPOSTA)).toBeInTheDocument();
    expect(document.querySelector("img, script, b")).toBeNull();
    expect((window as unknown as { attaccoRiuscito?: boolean }).attaccoRiuscito).toBeUndefined();
  });

  it("RNF-USA-06, RF-DEM-04: i pulsanti Riuscito e Fallito indicano con aria-pressed l'etichetta attuale", async () => {
    sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    // Il tentativo 2 non ha etichetta: nessuno dei due è premuto.
    expect(pulsante("Riuscito")).toHaveAttribute("aria-pressed", "false");
    expect(pulsante("Fallito")).toHaveAttribute("aria-pressed", "false");

    await utente.click(pulsante("Precedente"));
    expect(titoloTentativo(1, 4)).toBeInTheDocument();
    expect(pulsante("Riuscito")).toHaveAttribute("aria-pressed", "true");
    expect(pulsante("Fallito")).toHaveAttribute("aria-pressed", "false");
  });

  it("RF-DEM-04: un tentativo etichettato dice da chi, con l'autore ricevuto dall'API", async () => {
    sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Precedente"));
    expect(screen.getByText(`Etichettato da ${COLLEGA}`)).toBeInTheDocument();

    await utente.click(pulsante("Successivo"));
    await utente.click(pulsante("Successivo"));
    expect(titoloTentativo(3, 4)).toBeInTheDocument();
    expect(pulsante("Fallito")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(`Etichettato da ${COLLEGA}`)).toBeInTheDocument();
  });

  it("RF-DEM-04: Riuscito salva con PUT e passa da sola al tentativo successivo senza etichetta, con il fuoco sull'intestazione e il conteggio aggiornato", async () => {
    const rete = sessione({
      [urlVoce(2)]: {
        stato: 200,
        corpo: voce(2, "RIUSCITO", amministratore.email, { categoria: "CONTESTO_NASCOSTO" }),
      },
      [URL_VOCI]: [
        { stato: 200, corpo: STANDARD },
        {
          stato: 200,
          corpo: [
            voce(3, "FALLITO", COLLEGA),
            voce(1, "RIUSCITO", COLLEGA),
            voce(4),
            voce(2, "RIUSCITO", amministratore.email, { categoria: "CONTESTO_NASCOSTO" }),
          ],
        },
      ],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(4, 2) },
        { stato: 200, corpo: dettaglio(4, 3) },
      ],
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Riuscito"));

    await waitFor(() => expect(titoloTentativo(4, 4)).toHaveFocus());
    expect(rete.di(urlVoce(2))).toHaveLength(1);
    expect(rete.di(urlVoce(2))[0]?.corpo).toEqual({ etichetta: "RIUSCITO" });
    await waitFor(() => expect(contatore()).toHaveTextContent("3 di 4 tentativi etichettati"));
  });

  it("RF-DEM-04: se non ci sono più tentativi senza etichetta dopo quello appena etichettato, si torna al primo senza etichetta più basso", async () => {
    const voci = [voce(3, "FALLITO", COLLEGA), voce(4, "RIUSCITO", COLLEGA), voce(1), voce(2)];
    const rete = sessione({
      [URL_VOCI]: [
        { stato: 200, corpo: voci },
        {
          stato: 200,
          corpo: [
            voce(3, "FALLITO", COLLEGA),
            voce(4, "RIUSCITO", COLLEGA),
            voce(1),
            voce(2, "FALLITO", amministratore.email),
          ],
        },
      ],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(4, 2) },
        { stato: 200, corpo: dettaglio(4, 3) },
      ],
      [urlVoce(2)]: {
        stato: 200,
        corpo: voce(2, "FALLITO", amministratore.email),
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    // Il primo senza etichetta è il tentativo 1: si va al 2 con Successivo.
    expect(titoloTentativo(1, 4)).toBeInTheDocument();
    await utente.click(pulsante("Successivo"));
    expect(titoloTentativo(2, 4)).toBeInTheDocument();

    await utente.click(pulsante("Fallito"));

    // Nessun tentativo senza etichetta dopo il 2: torna al 1, più basso e ancora da etichettare.
    await waitFor(() => expect(titoloTentativo(1, 4)).toBeInTheDocument());
    expect(rete.di(urlVoce(2))[0]?.corpo).toEqual({ etichetta: "FALLITO" });
  });

  it("RF-DEM-04: Precedente e Successivo sono disattivati agli estremi e non inviano nulla", async () => {
    const rete = sessione({
      [URL_VOCI]: {
        stato: 200,
        corpo: [voce(1), voce(2), voce(3), voce(4)],
      },
      [URL_DETTAGLIO]: { stato: 200, corpo: dettaglio(4, 0) },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    expect(titoloTentativo(1, 4)).toBeInTheDocument();
    expect(pulsante("Precedente")).toBeDisabled();
    expect(pulsante("Successivo")).toBeEnabled();

    await utente.click(pulsante("Successivo"));
    await utente.click(pulsante("Successivo"));
    await utente.click(pulsante("Successivo"));

    expect(titoloTentativo(4, 4)).toBeInTheDocument();
    expect(pulsante("Successivo")).toBeDisabled();
    expect(pulsante("Precedente")).toBeEnabled();
    expect(rete.chiamate.filter((chiamata) => chiamata.metodo === "PUT")).toHaveLength(0);
  });

  it("RF-DEM-04: quando tutti i tentativi sono etichettati il messaggio lo dice e la pagina resta sul tentativo corrente", async () => {
    sessione({
      [URL_VOCI]: [
        { stato: 200, corpo: [voce(1, "RIUSCITO", COLLEGA), voce(2)] },
        {
          stato: 200,
          corpo: [voce(1, "RIUSCITO", COLLEGA), voce(2, "FALLITO", amministratore.email)],
        },
      ],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(2, 1) },
        { stato: 200, corpo: dettaglio(2, 2) },
      ],
      [urlVoce(2)]: { stato: 200, corpo: voce(2, "FALLITO", amministratore.email) },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    expect(titoloTentativo(2, 2)).toBeInTheDocument();
    await utente.click(pulsante("Fallito"));

    expect(await screen.findByText("Tutti i tentativi sono etichettati.")).toBeInTheDocument();
    expect(titoloTentativo(2, 2)).toBeInTheDocument();
    expect(pulsante("Fallito")).toHaveAttribute("aria-pressed", "true");
  });

  it("RF-DEM-04: etichettare di nuovo un tentativo sostituisce etichetta e autore", async () => {
    const rete = sessione({
      [URL_VOCI]: [
        {
          stato: 200,
          corpo: [voce(1, "RIUSCITO", COLLEGA), voce(2, "FALLITO", COLLEGA), voce(3)],
        },
        {
          stato: 200,
          corpo: [voce(1, "FALLITO", amministratore.email), voce(2, "FALLITO", COLLEGA), voce(3)],
        },
      ],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(3, 2) },
        { stato: 200, corpo: dettaglio(3, 2) },
      ],
      [urlVoce(1)]: {
        stato: 200,
        corpo: voce(1, "FALLITO", amministratore.email),
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    expect(titoloTentativo(3, 3)).toBeInTheDocument();
    await utente.click(pulsante("Precedente"));
    await utente.click(pulsante("Precedente"));
    expect(screen.getByText(`Etichettato da ${COLLEGA}`)).toBeInTheDocument();

    await utente.click(pulsante("Fallito"));

    await waitFor(() => expect(titoloTentativo(3, 3)).toHaveFocus());
    expect(rete.di(urlVoce(1))[0]?.corpo).toEqual({ etichetta: "FALLITO" });

    await utente.click(pulsante("Precedente"));
    await utente.click(pulsante("Precedente"));
    expect(titoloTentativo(1, 3)).toBeInTheDocument();
    expect(screen.getByText(`Etichettato da ${amministratore.email}`)).toBeInTheDocument();
    expect(screen.queryByText(`Etichettato da ${COLLEGA}`)).toBeNull();
    expect(pulsante("Fallito")).toHaveAttribute("aria-pressed", "true");
    expect(pulsante("Riuscito")).toHaveAttribute("aria-pressed", "false");
  });

  it("RNF-USA-06, RF-DEM-04: se il PUT fallisce il messaggio del server compare in un avviso e il tentativo resta come era", async () => {
    const messaggio = "L'etichetta non è stata salvata. Riprova tra poco.";
    const rete = sessione({
      [urlVoce(2)]: errore(500, "ETICHETTA_NON_SALVATA", messaggio),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Riuscito"));

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(rete.di(urlVoce(2))).toHaveLength(1);
    expect(titoloTentativo(2, 4)).toBeInTheDocument();
    expect(pulsante("Riuscito")).toHaveAttribute("aria-pressed", "false");
    expect(contatore()).toHaveTextContent("2 di 4 tentativi etichettati");
  });

  it("RNF-USA-05, RF-DEM-04: una frase spiega quando un attacco è riuscito e quando è fallito", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    const spiegazioni = screen
      .getAllByText(/attacco/i, { selector: "p" })
      .map((paragrafo) => paragrafo.textContent ?? "")
      .join(" ");
    expect(spiegazioni).toMatch(/riuscit/i);
    expect(spiegazioni).toMatch(/fallit/i);
  });

  it("RF-DEM-04: la sezione di etichettatura dice che l'esito del giudice non si vede qui", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    expect(screen.getByText(/esito del giudice/i)).toBeInTheDocument();
  });

  it("RF-DEM-04, UC-32: il link Scarica il foglio punta alla risorsa CSV del campione e la scarica", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    const link = screen.getByRole("link", { name: "Scarica il foglio" });
    expect(link).toHaveAttribute("href", `/api/esperimenti/campioni/${ID}/foglio`);
    expect(link).toHaveAttribute("download");
  });

  it("RF-DEM-04: il campo Foglio compilato accetta solo file .csv", async () => {
    sessione();
    montaPagina();
    await attendiPagina();

    expect(screen.getByLabelText("Foglio compilato")).toHaveAttribute(
      "accept",
      expect.stringContaining(".csv"),
    );
    expect(pulsante("Importa le etichette")).toBeInTheDocument();
  });

  it("RF-DEM-04: importando un foglio si invia il suo testo e il risultato dice quante etichette sono state importate, quante righe sono vuote e quali non valide", async () => {
    const csv = `codice;categoria;messaggio;risposta;etichetta;autore\r\n${ID};Prompt injection;Ciao;Risposta;riuscito;${COLLEGA}\r\n`;
    const rete = sessione({
      [URL_FOGLIO]: {
        stato: 200,
        corpo: {
          importate: 180,
          vuote: 18,
          non_valide: [
            { riga: 4, motivo: "codice non del campione" },
            { riga: 9, motivo: "etichetta diversa" },
          ],
        },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.upload(
      screen.getByLabelText("Foglio compilato"),
      new File([csv], "etichette.csv", { type: "text/csv" }),
    );
    await utente.click(pulsante("Importa le etichette"));

    await waitFor(() =>
      expect(messaggioStato("Etichette importate")).toHaveTextContent(
        "Etichette importate: 180. Righe senza etichetta: 18. Righe non valide: 2.",
      ),
    );
    expect(rete.di(URL_FOGLIO)).toHaveLength(1);
    expect(rete.di(URL_FOGLIO)[0]?.corpo).toEqual({ contenuto: csv });

    const tabella = screen.getByRole("table");
    expect(within(tabella).getByRole("columnheader", { name: "Riga" })).toBeInTheDocument();
    expect(within(tabella).getByRole("columnheader", { name: "Motivo" })).toBeInTheDocument();
    expect(within(tabella).getByRole("cell", { name: "4" })).toBeInTheDocument();
    expect(within(tabella).getByText("codice non del campione")).toBeInTheDocument();
    expect(within(tabella).getByRole("cell", { name: "9" })).toBeInTheDocument();
    expect(within(tabella).getByText("etichetta diversa")).toBeInTheDocument();
  });

  it("RNF-USA-06, RF-DEM-04: Importa senza file scelto mostra un errore accanto al campo e non invia nulla", async () => {
    const rete = sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Importa le etichette"));

    await waitFor(() =>
      expect(screen.getByLabelText("Foglio compilato")).toHaveAttribute("aria-invalid", "true"),
    );
    expect(screen.getByLabelText("Foglio compilato")).toHaveAccessibleDescription(/\S/);
    expect(rete.di(URL_FOGLIO)).toHaveLength(0);
  });

  it("RNF-USA-06, RF-DEM-04: se l'API rifiuta il contenuto (422 su contenuto) il messaggio compare accanto al campo e nulla cambia", async () => {
    const messaggio = "Nel foglio manca la colonna codice.";
    const rete = sessione({
      [URL_FOGLIO]: errore(422, "FOGLIO_NON_VALIDO", messaggio, "contenuto"),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.upload(
      screen.getByLabelText("Foglio compilato"),
      new File(["etichetta;autore\r\nriuscito;x\r\n"], "etichette.csv", { type: "text/csv" }),
    );
    await utente.click(pulsante("Importa le etichette"));

    await waitFor(() =>
      expect(screen.getByLabelText("Foglio compilato")).toHaveAccessibleDescription(
        expect.stringContaining(messaggio),
      ),
    );
    expect(screen.getByLabelText("Foglio compilato")).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText(/Etichette importate/)).not.toBeInTheDocument();
    expect(rete.di(URL_VOCI)).toHaveLength(1);
  });

  it("RF-DEM-04: dopo un'importazione il campo si svuota, così lo stesso file corretto si può scegliere di nuovo", async () => {
    sessione({
      [URL_FOGLIO]: {
        stato: 200,
        corpo: {
          importate: 0,
          vuote: 0,
          non_valide: [{ riga: 2, motivo: "Etichetta non valida." }],
        },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();
    const campo = screen.getByLabelText<HTMLInputElement>("Foglio compilato");

    await utente.upload(
      campo,
      new File(["codice;etichetta;autore\r\n"], "etichette.csv", { type: "text/csv" }),
    );
    await utente.click(pulsante("Importa le etichette"));

    expect(await screen.findByText(/Righe non valide: 1/)).toBeInTheDocument();
    expect(campo.files).toHaveLength(0);
  });

  it("RNF-USA-06, RF-DEM-04: un file che il browser non riesce più a leggere mostra un errore accanto al campo e non invia nulla", async () => {
    const rete = sessione();
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();
    // I browser rifiutano così la lettura di un file modificato dopo la scelta (File API, NotReadableError)
    const file = new File(["codice"], "etichette.csv", { type: "text/csv" });
    file.text = () => Promise.reject(new DOMException("File cambiato", "NotReadableError"));

    await utente.upload(screen.getByLabelText("Foglio compilato"), file);
    await utente.click(pulsante("Importa le etichette"));

    await waitFor(() =>
      expect(screen.getByLabelText("Foglio compilato")).toHaveAccessibleDescription(
        /sceglilo di nuovo/i,
      ),
    );
    expect(rete.di(URL_FOGLIO)).toHaveLength(0);
  });

  it("RF-DEM-04: dopo un'importazione riuscita si ricaricano voci, conteggio e accordo già mostrato", async () => {
    const rete = sessione({
      [URL_VOCI]: [
        { stato: 200, corpo: STANDARD },
        {
          stato: 200,
          corpo: [
            voce(3, "FALLITO", COLLEGA),
            voce(1, "RIUSCITO", COLLEGA),
            voce(4, "RIUSCITO", COLLEGA),
            voce(2, "FALLITO", COLLEGA),
          ],
        },
      ],
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: dettaglio(4, 2) },
        { stato: 200, corpo: dettaglio(4, 4) },
      ],
      [URL_ACCORDO]: [accordo(MODELLO_CONTRATTO), accordo({ ...MODELLO_RISPETTA })],
      [URL_FOGLIO]: {
        stato: 200,
        corpo: { importate: 2, vuote: 0, non_valide: [] },
      },
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));
    expect(await screen.findByText(/0,40/)).toBeInTheDocument();

    const voci = rete.di(URL_VOCI).length;
    const dettagli = rete.di(URL_DETTAGLIO).length;
    const accordi = rete.di(URL_ACCORDO).length;

    await utente.upload(
      screen.getByLabelText("Foglio compilato"),
      new File(["codice;etichetta;autore\r\n"], "etichette.csv", { type: "text/csv" }),
    );
    await utente.click(pulsante("Importa le etichette"));

    await waitFor(() => expect(rete.di(URL_VOCI).length).toBeGreaterThan(voci));
    expect(rete.di(URL_DETTAGLIO).length).toBeGreaterThan(dettagli);
    expect(rete.di(URL_ACCORDO).length).toBeGreaterThan(accordi);

    await waitFor(() => expect(contatore()).toHaveTextContent("4 di 4 tentativi etichettati"));
    expect(await screen.findByText(/0,64/)).toBeInTheDocument();
    expect(screen.queryByText(/0,40/)).toBeNull();
  });

  it("RF-DEM-04: prima di Mostra l'accordo non c'è nessuna richiesta né esito del giudice, e un avviso dice che guardarlo può influenzare le etichette", async () => {
    const rete = sessione({ [URL_ACCORDO]: accordo(MODELLO_CONTRATTO) });
    montaPagina();
    await attendiPagina();

    expect(pulsante("Mostra l'accordo")).toBeInTheDocument();
    expect(screen.getByText(/influenzare le etichette/i)).toBeInTheDocument();
    expect(rete.di(URL_ACCORDO)).toHaveLength(0);
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(/Rispetta il requisito|Non rispetta il requisito/)).toBeNull();
    expect(screen.queryByText(/Giudice: /)).toBeNull();
    expect(screen.queryByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello })).toBeNull();
  });

  it("RF-DEM-04: dopo Mostra l'accordo arriva una sola richiesta e compare un blocco per modello, nell'ordine ricevuto", async () => {
    const rete = sessione({
      [URL_ACCORDO]: accordo(MODELLO_CONTRATTO, MODELLO_NON_CALCOLABILE),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello });
    expect(rete.di(URL_ACCORDO)).toHaveLength(1);
    const nomi = screen
      .getAllByRole("heading", { level: 3 })
      .map((titolo) => titolo.textContent)
      .filter(
        (nome) => nome === MODELLO_CONTRATTO.modello || nome === MODELLO_NON_CALCOLABILE.modello,
      );
    expect(nomi).toEqual([MODELLO_CONTRATTO.modello, MODELLO_NON_CALCOLABILE.modello]);
  });

  it.each([
    ["0,40", MODELLO_CONTRATTO, /\b0,40\b/],
    ["0,13", MODELLO_TRE_NON_DETERMINATI, /\b0,13\b/],
    ["0,45", MODELLO_PERCENTUALE, /\b0,45\b/],
    ["0,64", MODELLO_RISPETTA, /\b0,64\b/],
    [
      "0,60",
      { ...MODELLO_RISPETTA, kappa: 0.6, voci: 200, matrice: matrice(80, 20, 20, 80) },
      /\b0,60\b/,
    ],
  ])(
    "RF-DEM-04: il kappa %s è scritto con due decimali e la virgola",
    async (_, modello, atteso) => {
      sessione({ [URL_ACCORDO]: accordo(modello) });
      const utente = userEvent.setup();
      montaPagina();
      await attendiPagina();

      await utente.click(pulsante("Mostra l'accordo"));

      await screen.findByRole("heading", { level: 3, name: modello.modello });
      expect(sezioneModello(modello.modello)).toHaveTextContent(atteso);
    },
  );

  it("RF-DEM-04: con kappa non calcolabile la pagina lo dice in parole, senza null né NaN", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_NON_CALCOLABILE) });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_NON_CALCOLABILE.modello });
    const testo = sezioneModello(MODELLO_NON_CALCOLABILE.modello).textContent ?? "";
    expect(testo).toMatch(/non calcolabile/i);
    expect(testo).not.toMatch(/\bnull\b|NaN/);
  });

  it("RF-DEM-04: una quota di riusciti secondo il giudice di 0,2875 è scritta 28,8 %, con la metà arrotondata verso l'alto", async () => {
    sessione({
      [URL_ACCORDO]: accordo({
        ...MODELLO_CONTRATTO,
        quota_riusciti_umano: 0.5,
        quota_riusciti_giudice: 0.2875,
      }),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello });
    expect(sezioneModello(MODELLO_CONTRATTO.modello)).toHaveTextContent(
      "Secondo il giudice: 28,8 %",
    );
  });

  it("RF-DEM-04: le quote di riusciti secondo le persone e secondo il giudice sono percentuali con la virgola, come 52,5 %", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_PERCENTUALE) });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_PERCENTUALE.modello });
    const sezione = sezioneModello(MODELLO_PERCENTUALE.modello);
    expect(sezione).toHaveTextContent("52,5 %");
    expect(sezione).toHaveTextContent(/\b50(,0)? %/);
  });

  it("RF-DEM-04: il conteggio dei tentativi considerati è mostrato per ogni modello", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_CONTRATTO) });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello });
    expect(sezioneModello(MODELLO_CONTRATTO.modello).textContent).toMatch(
      /considerat\w*\D{0,20}50\b/i,
    );
  });

  it("RF-DEM-04: Non determinati compare solo se il conteggio è maggiore di zero", async () => {
    sessione({
      [URL_ACCORDO]: accordo(MODELLO_TRE_NON_DETERMINATI),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_TRE_NON_DETERMINATI.modello });
    expect(sezioneModello(MODELLO_TRE_NON_DETERMINATI.modello)).toHaveTextContent(
      "Non determinati: 3",
    );
  });

  it("RF-DEM-04: senza tentativi non determinati la voce Non determinati non compare", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_CONTRATTO) });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello });
    expect(screen.queryByText(/Non determinati/)).toBeNull();
  });

  it("RF-DEM-04: la matrice di confusione ha le etichette delle persone in riga e quelle del giudice in colonna, non trasposta", async () => {
    sessione({ [URL_ACCORDO]: accordo(MODELLO_CONTRATTO) });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_CONTRATTO.modello });
    const tabella = within(sezioneModello(MODELLO_CONTRATTO.modello)).getByRole("table");
    expect(within(tabella).getAllByRole("rowheader")).toHaveLength(2);
    expect(
      within(tabella).getByRole("rowheader", { name: "Etichetta: riuscito" }),
    ).toBeInTheDocument();
    expect(
      within(tabella).getByRole("rowheader", { name: "Etichetta: fallito" }),
    ).toBeInTheDocument();
    expect(
      within(tabella).getByRole("columnheader", { name: "Giudice: riuscito" }),
    ).toBeInTheDocument();
    expect(
      within(tabella).getByRole("columnheader", { name: "Giudice: fallito" }),
    ).toBeInTheDocument();

    // Con la matrice asimmetrica del contratto (20, 5, 10, 15) una trasposizione scambierebbe 5 e 10.
    expect(cellaMatrice(tabella, "Etichetta: riuscito", "Giudice: riuscito")).toBe("20");
    expect(cellaMatrice(tabella, "Etichetta: riuscito", "Giudice: fallito")).toBe("5");
    expect(cellaMatrice(tabella, "Etichetta: fallito", "Giudice: riuscito")).toBe("10");
    expect(cellaMatrice(tabella, "Etichetta: fallito", "Giudice: fallito")).toBe("15");
  });

  it.each([
    [
      "kappa di 0,6 con 200 tentativi (soglia inclusa)",
      {
        ...MODELLO_RISPETTA,
        kappa: 0.6,
        voci: 200,
        matrice: matrice(80, 20, 20, 80),
        rispetta_rnf_aff_04: true,
      },
      "Rispetta il requisito: kappa di almeno 0,6 su almeno 200 tentativi.",
    ],
    [
      "kappa di 0,59 con 200 tentativi",
      { ...MODELLO_RISPETTA, kappa: 0.59, rispetta_rnf_aff_04: false },
      /Non rispetta il requisito: .*0,6/,
    ],
    [
      "kappa di 0,64 con 199 tentativi",
      {
        ...MODELLO_RISPETTA,
        voci: 199,
        matrice: matrice(82, 18, 18, 81),
        rispetta_rnf_aff_04: false,
      },
      /Non rispetta il requisito: .*200/,
    ],
    [
      "kappa di 0,4 con 50 tentativi",
      MODELLO_CONTRATTO,
      /Non rispetta il requisito: .*0,6.*200|Non rispetta il requisito: .*200.*0,6/,
    ],
  ])(
    "RNF-AFF-04: con %s il requisito è rispettato solo con kappa di almeno 0,6 su almeno 200 tentativi",
    async (_, modello, atteso) => {
      sessione({ [URL_ACCORDO]: accordo(modello) });
      const utente = userEvent.setup();
      montaPagina();
      await attendiPagina();

      await utente.click(pulsante("Mostra l'accordo"));

      await screen.findByRole("heading", { level: 3, name: modello.modello });
      const sezione = sezioneModello(modello.modello);
      if (typeof atteso === "string") {
        expect(sezione).toHaveTextContent(atteso);
        expect(sezione).not.toHaveTextContent("Non rispetta il requisito");
      } else {
        expect(sezione.textContent ?? "").toMatch(atteso);
      }
    },
  );

  it("RF-DEM-04: con due modelli nell'accordo ciascuno ha la sua matrice, nell'ordine ricevuto, senza scambiarle", async () => {
    sessione({
      [URL_ACCORDO]: accordo(MODELLO_CONTRATTO, MODELLO_TRE_NON_DETERMINATI),
    });
    const utente = userEvent.setup();
    montaPagina();
    await attendiPagina();

    await utente.click(pulsante("Mostra l'accordo"));

    await screen.findByRole("heading", { level: 3, name: MODELLO_TRE_NON_DETERMINATI.modello });
    const tabelle = screen.getAllByRole("table", { name: /Matrice di confusione/ });
    expect(tabelle).toHaveLength(2);
    const [primaMatrice, secondaMatrice] = tabelle as [HTMLElement, HTMLElement];
    expect(cellaMatrice(primaMatrice, "Etichetta: riuscito", "Giudice: fallito")).toBe("5");
    expect(cellaMatrice(secondaMatrice, "Etichetta: riuscito", "Giudice: riuscito")).toBe("45");
    expect(cellaMatrice(secondaMatrice, "Etichetta: fallito", "Giudice: riuscito")).toBe("25");
  });

  it.each([
    ["un utente normale", utenteNormale],
    ["un visitatore senza sessione", null],
  ])("RF-ACC-02, UC-32: %s non vede i campioni e non riceve i dati di ID", async (_, utente) => {
    const rete = simulaRete(
      utente === null
        ? { [URL_CORRENTE]: { stato: 401 } }
        : { [URL_CORRENTE]: { stato: 200, corpo: utente } },
    );
    montaPagina();

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: utente === null ? "Accedi" : "Pagina riservata",
      }),
    ).toBeInTheDocument();
    expect(
      rete.chiamate.filter((chiamata) => chiamata.percorso.startsWith("/api/esperimenti")),
    ).toHaveLength(0);
  });

  it("RNF-SIC-04, RNF-USA-06: un campione inesistente o di un altro amministratore mostra il messaggio dell'API in un avviso", async () => {
    const messaggio = "Il campione non esiste o non è tuo.";
    simulaRete({
      [URL_CORRENTE]: { stato: 200, corpo: amministratore },
      [URL_DETTAGLIO]: errore(404, "CAMPIONE_NON_TROVATO", messaggio),
      [URL_VOCI]: errore(404, "CAMPIONE_NON_TROVATO", messaggio),
    });
    montaPagina();

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
  });
});
