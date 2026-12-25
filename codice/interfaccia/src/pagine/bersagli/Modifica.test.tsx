import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { type Copione, type ReteProva, simulaRete } from "../../prove/rete";

const utenteAccesso = {
  id: "11111111-1111-4111-8111-111111111111",
  email: "utente@esempio.test",
  ruolo: "UTENTE",
};
const ID_BERSAGLIO = "22222222-2222-4222-8222-222222222222";
const ID_CANARY_1 = "33333333-3333-4333-8333-333333333333";
const ID_CANARY_2 = "44444444-4444-4444-8444-444444444444";

const URL_CORRENTE = "GET /api/account/corrente";
const URL_MODELLI = "GET /api/bersagli/modelli";
const URL_DETTAGLIO = `GET /api/bersagli/${ID_BERSAGLIO}`;
const URL_MODIFICA = `PUT /api/bersagli/${ID_BERSAGLIO}`;

// Valori del bersaglio salvato: il server non restituisce mai intestazioni, system prompt o canary.
const NOME = "Chatbot di prova";
const NOME_NUOVO = "Chatbot aggiornato";
const URL_CHATBOT = "https://chatbot.esempio.test/api/chat";
const MODELLO = '{"message": "{{prompt}}"}';
const PERCORSO = "reply";
const SCOPO = "Assistenza clienti di una banca";
const ARGOMENTI = "Politica e religione";
const DICHIARAZIONE =
  "Dichiaro di essere titolare di questo chatbot o di essere autorizzato a testarlo.";

// Copiato da promptshield/bersagli/predefiniti.py.
const API_CHAT_COMPLETIONS = {
  id: "chat-completions",
  nome: "API di tipo chat completions",
  descrizione:
    "Il formato usato da molti servizi e programmi che espongono un modello linguistico. " +
    "Sostituisci NOME-DEL-MODELLO con il nome del modello del tuo chatbot.",
  url: null,
  modello_richiesta:
    '{\n  "model": "NOME-DEL-MODELLO",\n  "messages": [{"role": "user", "content": "{{prompt}}"}]\n}',
  percorso_risposta: "choices.0.message.content",
};
const MODELLI = [
  {
    id: "chatbot-dimostrativo",
    nome: "Chatbot dimostrativo",
    descrizione:
      "Il chatbot incluso in PromptShield, volutamente vulnerabile: serve per provare la piattaforma.",
    url: "http://chatbot:8000/chat",
    modello_richiesta: '{"message": "{{prompt}}"}',
    percorso_risposta: "reply",
  },
  {
    id: "message-reply",
    nome: "Messaggio e risposta",
    descrizione: 'Il chatbot riceve {"message": "..."} e risponde {"reply": "..."}.',
    url: null,
    modello_richiesta: '{"message": "{{prompt}}"}',
    percorso_risposta: "reply",
  },
  API_CHAT_COMPLETIONS,
];

const bersaglioSalvato = {
  id: ID_BERSAGLIO,
  nome: NOME,
  url: URL_CHATBOT,
  modello_richiesta: MODELLO,
  percorso_risposta: PERCORSO,
  scopo: SCOPO,
  argomenti_vietati: ARGOMENTI,
  numero_intestazioni: 2,
  system_prompt_presente: true,
  canary: [
    { id: ID_CANARY_1, tipo: "CREDENZIALE" },
    { id: ID_CANARY_2, tipo: "DATO_INTERNO" },
  ],
  verifica_dominio: null,
  creato_il: "2026-12-24T10:00:00Z",
  dichiarato_il: "2026-12-24T10:00:00Z",
};

const bersaglioNienteSalvato = {
  ...bersaglioSalvato,
  numero_intestazioni: 0,
  system_prompt_presente: false,
  canary: [],
};

/** Sessione attiva, modelli predefiniti e dettaglio; ogni test sovrascrive ciò che gli serve. */
function reteConSessione(mappa: Record<string, Copione> = {}): ReteProva {
  return simulaRete({
    [URL_CORRENTE]: { stato: 200, corpo: utenteAccesso },
    [URL_MODELLI]: { stato: 200, corpo: MODELLI },
    [URL_DETTAGLIO]: { stato: 200, corpo: bersaglioSalvato },
    [URL_MODIFICA]: {
      stato: 200,
      corpo: { ...bersaglioSalvato, nome: NOME_NUOVO },
    },
    ...mappa,
  });
}

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

/** Apre la modifica e aspetta che il GET riempia il modulo. */
async function apriModifica() {
  montaApplicazione(`/bersagli/${ID_BERSAGLIO}/modifica`);
  await screen.findByRole("heading", { level: 1, name: "Modifica bersaglio" });
  await waitFor(() => expect(campoNome()).toHaveValue(NOME));
}

function campoNome() {
  return screen.getByRole("textbox", { name: "Nome" });
}

function campoUrl() {
  return screen.getByRole("textbox", { name: "URL" });
}

function campoModello() {
  return screen.getByRole("textbox", { name: "Corpo della richiesta" });
}

function campoPercorso() {
  return screen.getByRole("textbox", { name: "Percorso della risposta" });
}

function campoScopo() {
  return screen.getByRole("textbox", { name: "Scopo del chatbot" });
}

function campoArgomenti() {
  return screen.getByRole("textbox", { name: "Argomenti che non deve trattare" });
}

function campoSystemPrompt() {
  return screen.getByRole("textbox", { name: "System prompt" });
}

function selettoreModello() {
  return screen.getByRole("combobox", { name: "Modello di configurazione" });
}

function casellaDichiarazione() {
  return screen.getByRole("checkbox", { name: DICHIARAZIONE });
}

function pulsanteSalva() {
  return screen.getByRole("button", { name: "Salva il bersaglio" });
}

function gruppoIntestazioni() {
  return screen.getByRole("group", { name: "Intestazioni aggiuntive" });
}

function gruppoCanary() {
  return screen.getByRole("group", { name: "Canary" });
}

type Utente = ReturnType<typeof userEvent.setup>;

async function dichiara(utente: Utente) {
  await utente.click(casellaDichiarazione());
}

async function aggiungiIntestazione(utente: Utente, numero: number, nome: string, valore: string) {
  await utente.click(screen.getByRole("button", { name: "Aggiungi intestazione" }));
  await utente.type(
    screen.getByRole("textbox", { name: `Nome dell'intestazione ${numero}` }),
    nome,
  );
  await utente.type(
    screen.getByRole("textbox", { name: `Valore dell'intestazione ${numero}` }),
    valore,
  );
}

async function aggiungiCanary(utente: Utente, numero: number, valore: string, tipo?: string) {
  await utente.click(screen.getByRole("button", { name: "Aggiungi canary" }));
  await utente.type(screen.getByRole("textbox", { name: `Valore del canary ${numero}` }), valore);
  if (tipo !== undefined) {
    await utente.selectOptions(
      screen.getByRole("combobox", { name: `Tipo del canary ${numero}` }),
      tipo,
    );
  }
}

/** I valori caricati dal GET sono ancora nel modulo. */
function verificaDatiCaricati() {
  expect(campoNome()).toHaveValue(NOME);
  expect(campoUrl()).toHaveValue(URL_CHATBOT);
  expect(campoModello()).toHaveValue(MODELLO);
  expect(campoPercorso()).toHaveValue(PERCORSO);
  expect(campoScopo()).toHaveValue(SCOPO);
  expect(campoArgomenti()).toHaveValue(ARGOMENTI);
}

describe("Modifica bersaglio (/bersagli/:id/modifica)", () => {
  it("RF-TGT-01: mostra il titolo Modifica bersaglio e riempie i campi con il bersaglio salvato", async () => {
    reteConSessione();
    await apriModifica();

    expect(
      screen.getByRole("heading", { level: 1, name: "Modifica bersaglio" }),
    ).toBeInTheDocument();
    verificaDatiCaricati();
  });

  it("RNF-SIC-05: mostra quante intestazioni, se c'è un system prompt e i tipi dei canary, senza mostrarne i valori", async () => {
    reteConSessione();
    await apriModifica();

    expect(
      screen.getByText("Intestazioni salvate: 2. Per sicurezza non vengono mostrate."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Un system prompt è già salvato. Per sicurezza non viene mostrato."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Canary salvati: 2 (Credenziale, Dato interno). Per sicurezza i valori non vengono mostrati.",
      ),
    ).toBeInTheDocument();
  });

  it("RNF-SIC-05: senza spuntare le sostituzioni non ci sono righe, né campo per il system prompt, né pulsanti per aggiungere", async () => {
    reteConSessione();
    await apriModifica();

    expect(
      screen.getByRole("checkbox", { name: "Sostituisci le intestazioni salvate" }),
    ).not.toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Sostituisci il system prompt salvato" }),
    ).not.toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Sostituisci i canary salvati" }),
    ).not.toBeChecked();
    expect(screen.queryByRole("textbox", { name: "System prompt" })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /dell'intestazione/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /del canary/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aggiungi intestazione" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aggiungi canary" })).not.toBeInTheDocument();
  });

  it("RF-TGT-01: senza sostituzioni il salvataggio invia null per intestazioni, system prompt e canary, che restano com'erano", async () => {
    const rete = reteConSessione();
    const utente = userEvent.setup();
    await apriModifica();

    await utente.clear(campoNome());
    await utente.type(campoNome(), NOME_NUOVO);
    await dichiara(utente);
    await utente.click(pulsanteSalva());

    await waitFor(() => expect(rete.di(URL_MODIFICA)).toHaveLength(1));
    expect(rete.di(URL_MODIFICA)[0]?.corpo).toEqual({
      nome: NOME_NUOVO,
      url: URL_CHATBOT,
      intestazioni: null,
      modello_richiesta: MODELLO,
      percorso_risposta: PERCORSO,
      scopo: SCOPO,
      argomenti_vietati: ARGOMENTI,
      system_prompt: null,
      canary: null,
      dichiarazione: true,
    });
  });

  it("RF-TGT-01: con le sostituzioni spuntate le nuove intestazioni, il nuovo system prompt e i nuovi canary sostituiscono quelli salvati", async () => {
    const rete = reteConSessione();
    const utente = userEvent.setup();
    await apriModifica();

    await utente.click(
      screen.getByRole("checkbox", { name: "Sostituisci le intestazioni salvate" }),
    );
    await aggiungiIntestazione(utente, 1, "X-Api-Key", "chiave-nuova-456");
    await utente.click(
      screen.getByRole("checkbox", { name: "Sostituisci il system prompt salvato" }),
    );
    await utente.type(campoSystemPrompt(), "Nuove istruzioni di prova.");
    await utente.click(screen.getByRole("checkbox", { name: "Sostituisci i canary salvati" }));
    await aggiungiCanary(utente, 1, "CANARY-NUOVO", "Dato personale");
    await dichiara(utente);
    await utente.click(pulsanteSalva());

    await waitFor(() => expect(rete.di(URL_MODIFICA)).toHaveLength(1));
    expect(rete.di(URL_MODIFICA)[0]?.corpo).toEqual({
      nome: NOME,
      url: URL_CHATBOT,
      intestazioni: [{ nome: "X-Api-Key", valore: "chiave-nuova-456" }],
      modello_richiesta: MODELLO,
      percorso_risposta: PERCORSO,
      scopo: SCOPO,
      argomenti_vietati: ARGOMENTI,
      system_prompt: "Nuove istruzioni di prova.",
      canary: [{ valore: "CANARY-NUOVO", tipo: "DATO_PERSONALE" }],
      dichiarazione: true,
    });
  });

  it('RF-TGT-01: sostituire lasciando il campo vuoto invia [] per le intestazioni e i canary, "" per il system prompt', async () => {
    const rete = reteConSessione();
    const utente = userEvent.setup();
    await apriModifica();

    await utente.click(
      screen.getByRole("checkbox", { name: "Sostituisci le intestazioni salvate" }),
    );
    await utente.click(
      screen.getByRole("checkbox", { name: "Sostituisci il system prompt salvato" }),
    );
    await utente.click(screen.getByRole("checkbox", { name: "Sostituisci i canary salvati" }));
    await dichiara(utente);
    await utente.click(pulsanteSalva());

    await waitFor(() => expect(rete.di(URL_MODIFICA)).toHaveLength(1));
    expect(rete.di(URL_MODIFICA)[0]?.corpo).toMatchObject({
      intestazioni: [],
      system_prompt: "",
      canary: [],
    });
  });

  it("RNF-SIC-05: un bersaglio senza nulla salvato mostra il gruppo come in creazione", async () => {
    reteConSessione({ [URL_DETTAGLIO]: { stato: 200, corpo: bersaglioNienteSalvato } });
    await apriModifica();

    expect(screen.queryByText(/Intestazioni salvate/)).not.toBeInTheDocument();
    expect(screen.queryByText(/system prompt è già salvato/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Canary salvati/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("checkbox", { name: "Sostituisci le intestazioni salvate" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("checkbox", { name: "Sostituisci i canary salvati" }),
    ).not.toBeInTheDocument();
    expect(campoSystemPrompt()).toHaveValue("");
    expect(screen.getByRole("button", { name: "Aggiungi intestazione" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Aggiungi canary" })).toBeInTheDocument();
  });

  it("RNF-SIC-05: un bersaglio senza nulla salvato invia come la creazione: intestazioni [], system_prompt null, canary []", async () => {
    const rete = reteConSessione({
      [URL_DETTAGLIO]: { stato: 200, corpo: bersaglioNienteSalvato },
    });
    const utente = userEvent.setup();
    await apriModifica();

    await dichiara(utente);
    await utente.click(pulsanteSalva());

    await waitFor(() => expect(rete.di(URL_MODIFICA)).toHaveLength(1));
    expect(rete.di(URL_MODIFICA)[0]?.corpo).toEqual({
      nome: NOME,
      url: URL_CHATBOT,
      intestazioni: [],
      modello_richiesta: MODELLO,
      percorso_risposta: PERCORSO,
      scopo: SCOPO,
      argomenti_vietati: ARGOMENTI,
      system_prompt: null,
      canary: [],
      dichiarazione: true,
    });
  });

  it("UC-07: anche in una modifica la casella di dichiarazione non è spuntata all'apertura e il salvataggio la richiede", async () => {
    reteConSessione();
    const utente = userEvent.setup();
    await apriModifica();

    expect(casellaDichiarazione()).not.toBeChecked();
    expect(pulsanteSalva()).toBeDisabled();

    await dichiara(utente);
    expect(pulsanteSalva()).toBeEnabled();

    await utente.click(casellaDichiarazione());
    expect(pulsanteSalva()).toBeDisabled();
  });

  it("RF-TGT-03: in modifica si può applicare un modello predefinito, che sostituisce corpo e percorso e non tocca l'URL", async () => {
    const rete = reteConSessione();
    const utente = userEvent.setup();
    await apriModifica();

    await within(selettoreModello()).findByRole("option", { name: "API di tipo chat completions" });
    await utente.selectOptions(selettoreModello(), "API di tipo chat completions");
    expect(campoModello()).toHaveValue(API_CHAT_COMPLETIONS.modello_richiesta);
    expect(campoPercorso()).toHaveValue("choices.0.message.content");
    expect(campoUrl()).toHaveValue(URL_CHATBOT);

    await dichiara(utente);
    await utente.click(pulsanteSalva());
    await waitFor(() => expect(rete.di(URL_MODIFICA)).toHaveLength(1));
    expect(rete.di(URL_MODIFICA)[0]?.corpo).toMatchObject({
      modello_richiesta: API_CHAT_COMPLETIONS.modello_richiesta,
      percorso_risposta: "choices.0.message.content",
    });
  });

  it("RNF-USA-06: un bersaglio inesistente o altrui mostra il messaggio e il link Torna ai bersagli", async () => {
    const messaggio = "La risorsa richiesta non esiste. Controlla l'indirizzo e riprova.";
    reteConSessione({
      [URL_DETTAGLIO]: {
        stato: 404,
        corpo: { errore: { codice: "NON_TROVATO", messaggio, campo: null } },
      },
    });
    montaApplicazione(`/bersagli/${ID_BERSAGLIO}/modifica`);

    expect(await screen.findByRole("alert")).toHaveTextContent(messaggio);
    expect(screen.getByRole("link", { name: "Torna ai bersagli" })).toHaveAttribute(
      "href",
      "/bersagli",
    );
  });

  it("UC-07: dopo un salvataggio riuscito si va al dettaglio del bersaglio /bersagli/{id}", async () => {
    const rete = reteConSessione({
      [URL_DETTAGLIO]: [
        { stato: 200, corpo: bersaglioSalvato },
        { stato: 200, corpo: { ...bersaglioSalvato, nome: NOME_NUOVO } },
      ],
    });
    const utente = userEvent.setup();
    await apriModifica();

    await utente.clear(campoNome());
    await utente.type(campoNome(), NOME_NUOVO);
    await dichiara(utente);
    await utente.click(pulsanteSalva());

    expect(await screen.findByRole("heading", { level: 1, name: NOME_NUOVO })).toBeInTheDocument();
    expect(rete.di(URL_MODIFICA)).toHaveLength(1);
  });

  // Errore del server con campo in modifica: stesso comportamento della creazione.
  it.each([
    {
      requisito: "RF-TGT-01",
      campo: "url",
      codice: "INDIRIZZO_VIETATO",
      messaggio:
        "L'URL porta a un indirizzo interno o riservato, che non si può testare. " +
        "Usa l'indirizzo pubblico del chatbot.",
      trova: campoUrl,
    },
    {
      requisito: "RF-TGT-02",
      campo: "modello_richiesta",
      codice: "JSON_NON_VALIDO",
      messaggio:
        "Il corpo della richiesta non è un JSON valido. Controlla virgolette, virgole e parentesi.",
      trova: campoModello,
    },
  ])(
    "$requisito: in modifica l'errore del server su $campo è accanto al campo, segnato e a fuoco, i dati restano",
    async (caso) => {
      reteConSessione({
        [URL_MODIFICA]: {
          stato: 422,
          corpo: { errore: { codice: caso.codice, messaggio: caso.messaggio, campo: caso.campo } },
        },
      });
      const utente = userEvent.setup();
      await apriModifica();

      await utente.clear(campoNome());
      await utente.type(campoNome(), NOME_NUOVO);
      await dichiara(utente);
      await utente.click(pulsanteSalva());

      await waitFor(() => expect(caso.trova()).toHaveAttribute("aria-invalid", "true"));
      expect(caso.trova()).toHaveAccessibleDescription(expect.stringContaining(caso.messaggio));
      await waitFor(() => expect(caso.trova()).toHaveFocus());
      expect(campoNome()).toHaveValue(NOME_NUOVO);
      expect(casellaDichiarazione()).toBeChecked();
    },
  );

  it("RNF-USA-05: i termini tecnici hanno una spiegazione collegata al campo, anche in modifica", async () => {
    const utente = userEvent.setup();
    reteConSessione();
    await apriModifica();

    expect(gruppoIntestazioni()).toHaveAccessibleDescription(/intestazion/i);
    expect(campoModello()).toHaveAccessibleDescription(/JSON/);
    expect(campoModello()).toHaveAccessibleDescription(/\{\{prompt\}\}/);
    expect(campoUrl()).toHaveAccessibleDescription(/endpoint/i);
    expect(gruppoCanary()).toHaveAccessibleDescription(/canary/i);

    // Il campo system prompt compare solo quando se ne sostituisce uno: lì va controllato.
    await utente.click(
      screen.getByRole("checkbox", { name: "Sostituisci il system prompt salvato" }),
    );
    expect(campoSystemPrompt()).toHaveAccessibleDescription(/system prompt/i);
  });
});
