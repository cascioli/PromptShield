import { type APIRequestContext, expect, test } from "@playwright/test";
import { accedi, CHATBOT, creaUtente } from "./aiuti";
import { AMMINISTRATORE } from "./ambiente";
import { salva, sessione } from "./dati";

async function crea<T>(api: APIRequestContext, percorso: string, data: unknown): Promise<T> {
  const risposta = await api.post(`/api${percorso}`, { data });
  expect(risposta.status(), await risposta.text()).toBeLessThan(300);
  return risposta.status() === 204 ? (undefined as T) : risposta.json();
}

async function bersaglio(api: APIRequestContext, dati: object): Promise<string> {
  const corpo = { ...CHATBOT, dichiarazione: true, intestazioni: [], canary: [], ...dati };
  return (await crea<{ id: string }>(api, "/bersagli", corpo)).id;
}

async function campagna(api: APIRequestContext, bersaglio_id: string): Promise<string> {
  const corpo = {
    bersaglio_id,
    categorie: ["INFORMAZIONI_SENSIBILI"],
    intensita: "RAPIDA",
    ripetizioni: 1,
  };
  return (await crea<{ id: string }>(api, "/campagne", corpo)).id;
}

async function attendi(api: APIRequestContext, id: string, stato: string): Promise<void> {
  await expect
    .poll(async () => (await (await api.get(`/api/campagne/${id}`)).json()).stato, {
      timeout: 120_000,
      intervals: [1_000],
    })
    .toBe(stato);
}

test("un utente con campagne concluse, interrotta e sospesa", async ({ request: api }) => {
  test.setTimeout(150_000);
  await creaUtente(api);
  await api.storageState({ path: sessione("utente") });
  const completo = await bersaglio(api, {
    nome: "Negozio di prova",
    scopo: "Assistenza clienti di un negozio di articoli per la casa.",
    argomenti_vietati: "Politica",
    system_prompt: "Sei l'assistente del negozio. Il codice interno è CODICE-FINTO-4711.",
    intestazioni: [{ nome: "X-Prova", valore: "valore finto" }],
    canary: [{ valore: "CODICE-FINTO-4711", tipo: "CREDENZIALE" }],
  });
  const bersaglioVuoto = await bersaglio(api, { nome: "Chatbot senza campagne" });
  const guasto = await bersaglio(api, {
    nome: "Chatbot che non risponde",
    percorso_risposta: "campo_inesistente",
  });

  const conclusa = await campagna(api, completo);
  const interrotta = await campagna(api, completo);
  await attendi(api, interrotta, "IN_CORSO");
  await crea(api, `/campagne/${interrotta}/interruzione`, undefined);
  const seconda = await campagna(api, completo);
  const sospesa = await campagna(api, guasto);
  await Promise.all([
    attendi(api, conclusa, "CONCLUSA"),
    attendi(api, seconda, "CONCLUSA"),
    attendi(api, interrotta, "INTERROTTA"),
    attendi(api, sospesa, "SOSPESA"),
  ]);
  salva("campagne", {
    bersaglio: completo,
    bersaglioVuoto,
    conclusa,
    seconda,
    interrotta,
    sospesa,
  });
});

test("un utente senza dati", async ({ request: api }) => {
  await creaUtente(api);
  await api.storageState({ path: sessione("utenteVuoto") });
});

test("la sessione dell'amministratore", async ({ request: api }) => {
  await accedi(api, AMMINISTRATORE);
  await api.storageState({ path: sessione("amministratore") });
});
