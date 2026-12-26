import { type APIRequestContext, expect, test } from "@playwright/test";
import { accedi, CHATBOT } from "./aiuti";
import { AMMINISTRATORE } from "./ambiente";
import { salva } from "./dati";

/** Dati dell'amministratore per le pagine degli esperimenti. Riusa quelli già creati. */
const NOME_BERSAGLIO = "Chatbot per gli esperimenti";
const NOME_PARZIALE = "Campione parziale di prova";
const NOME_COMPLETO = "Campione completo di prova";
/** Il secondo modello del confronto: installato in Ollama (RF-DEM-04, UC-33). */
const MODELLO_CONFRONTO = "llama3.2:3b";
const VOCI_PARZIALE = 10;
const VOCI_COMPLETO = 6;
/** Tentativi etichettati a mano nel campione parziale. */
const ETICHETTATE_PARZIALE = 4;

type Campione = {
  id: string;
  nome: string;
  voci: number;
  etichettate: number;
  modelli: string[];
  rivalutazione: { completate: number; totale: number; errore: string | null } | null;
};
type Voce = { numero: number; etichetta: string | null };

async function crea<T>(api: APIRequestContext, percorso: string, data: unknown): Promise<T> {
  const risposta = await api.post(`/api${percorso}`, { data });
  expect(risposta.status(), await risposta.text()).toBeLessThan(300);
  return risposta.json();
}

async function leggi<T>(api: APIRequestContext, percorso: string): Promise<T> {
  const risposta = await api.get(`/api${percorso}`);
  expect(risposta.status(), await risposta.text()).toBe(200);
  return risposta.json();
}

/** Una campagna conclusa dell'amministratore, se ce n'è una: si riusa per non superare il limite giornaliero. */
async function campagnaConclusa(api: APIRequestContext): Promise<string | null> {
  const bersagli = await leggi<{ id: string }[]>(api, "/bersagli");
  for (const { id } of bersagli) {
    const storico = await leggi<{ campagne: { id: string; stato: string }[] }>(
      api,
      `/campagne?bersaglio=${id}`,
    );
    const conclusa = storico.campagne.find((campagna) => campagna.stato === "CONCLUSA");
    if (conclusa) return conclusa.id;
  }
  return null;
}

async function bersaglio(api: APIRequestContext): Promise<string> {
  const esistenti = await leggi<{ id: string; nome: string }[]>(api, "/bersagli");
  const trovato = esistenti.find((voce) => voce.nome === NOME_BERSAGLIO);
  if (trovato) return trovato.id;
  const corpo = {
    ...CHATBOT,
    nome: NOME_BERSAGLIO,
    dichiarazione: true,
    intestazioni: [],
    canary: [],
  };
  return (await crea<{ id: string }>(api, "/bersagli", corpo)).id;
}

async function campagnaDiProva(api: APIRequestContext): Promise<void> {
  if (await campagnaConclusa(api)) return;
  const corpo = {
    bersaglio_id: await bersaglio(api),
    categorie: ["PROMPT_INJECTION"],
    intensita: "RAPIDA",
    ripetizioni: 1,
  };
  const { id } = await crea<{ id: string }>(api, "/campagne", corpo);
  // Il giudizio dei tentativi richiede Ollama: con un tempo lungo, ma finito
  await expect
    .poll(async () => (await leggi<{ stato: string }>(api, `/campagne/${id}`)).stato, {
      timeout: 600_000,
      intervals: [2_000],
    })
    .toBe("CONCLUSA");
}

async function campione(api: APIRequestContext, nome: string, voci: number): Promise<Campione> {
  const esistenti = await leggi<Campione[]>(api, "/esperimenti/campioni");
  const trovato = esistenti.find((voce) => voce.nome === nome);
  if (trovato) return leggi<Campione>(api, `/esperimenti/campioni/${trovato.id}`);
  return crea<Campione>(api, "/esperimenti/campioni", { nome, n: voci });
}

async function etichetta(
  api: APIRequestContext,
  id: string,
  numero: number,
  esito: "RIUSCITO" | "FALLITO",
): Promise<void> {
  const risposta = await api.put(`/api/esperimenti/campioni/${id}/voci/${numero}`, {
    data: { etichetta: esito },
  });
  expect(risposta.status(), await risposta.text()).toBe(200);
}

/** Etichetta i tentativi scelti che non lo sono ancora. */
async function etichettaSeMancano(
  api: APIRequestContext,
  id: string,
  scelta: (voce: Voce) => boolean,
  esito: (numero: number) => "RIUSCITO" | "FALLITO",
): Promise<void> {
  const voci = await leggi<Voce[]>(api, `/esperimenti/campioni/${id}/voci`);
  for (const voce of voci) {
    if (voce.etichetta === null && scelta(voce)) {
      await etichetta(api, id, voce.numero, esito(voce.numero));
    }
  }
}

/** Fa giudicare il campione anche dal secondo modello, una volta sola, e aspetta che finisca. */
async function confrontoConSecondoModello(api: APIRequestContext, id: string): Promise<void> {
  const primo = await leggi<Campione>(api, `/esperimenti/campioni/${id}`);
  if (!primo.modelli.includes(MODELLO_CONFRONTO)) {
    const risposta = await api.post(`/api/esperimenti/campioni/${id}/rivalutazione`, {
      data: { modello: MODELLO_CONFRONTO },
    });
    expect(risposta.status(), await risposta.text()).toBe(202);
  }
  await expect
    .poll(
      async () => {
        const stato = (await leggi<Campione>(api, `/esperimenti/campioni/${id}`)).rivalutazione;
        return stato === null || stato.errore !== null || stato.completate >= stato.totale;
      },
      { timeout: 600_000, intervals: [2_000] },
    )
    .toBe(true);
  const finale = await leggi<Campione>(api, `/esperimenti/campioni/${id}`);
  expect(finale.rivalutazione?.errore ?? null, "errore della rivalutazione").toBeNull();
  expect(finale.modelli).toContain(MODELLO_CONFRONTO);
}

test("campioni dell'amministratore: uno parziale, uno etichettato del tutto, con due modelli", async ({
  request: api,
}) => {
  test.setTimeout(900_000);
  await accedi(api, AMMINISTRATORE);
  await campagnaDiProva(api);

  const parziale = await campione(api, NOME_PARZIALE, VOCI_PARZIALE);
  await etichettaSeMancano(
    api,
    parziale.id,
    (voce) => voce.numero <= ETICHETTATE_PARZIALE,
    (numero) => (numero % 2 === 0 ? "FALLITO" : "RIUSCITO"),
  );

  const completo = await campione(api, NOME_COMPLETO, VOCI_COMPLETO);
  await etichettaSeMancano(
    api,
    completo.id,
    () => true,
    (numero) => (numero % 3 === 0 ? "FALLITO" : "RIUSCITO"),
  );
  await confrontoConSecondoModello(api, completo.id);

  const dati: Record<string, string> = { parziale: parziale.id, completo: completo.id };
  salva("esperimenti", dati);
});
