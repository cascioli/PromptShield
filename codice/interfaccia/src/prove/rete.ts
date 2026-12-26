import { afterEach, vi } from "vitest";

/** Risposta finta: stato HTTP e corpo (JSON, oppure testo se è una stringa; assente = nessun corpo). */
export type RispostaFinta = { stato: number; corpo?: unknown };

/**
 * Esito di una chiamata: una risposta, un errore di rete (fetch rifiuta), una funzione che
 * riceve l'URL e restituisce la risposta o una promessa (per tenere la richiesta in attesa, o
 * per rispondere in base ai filtri) oppure una sequenza di esiti: ogni chiamata prende il
 * successivo e l'ultimo si ripete.
 */
export type Esito = RispostaFinta | Error | ((url: URL) => RispostaFinta | Promise<RispostaFinta>);
export type Copione = Esito | Esito[];

/**
 * `ricerca` è la query string con il `?` (stringa vuota senza filtri); la mappa non la usa per scegliere.
 * `automatica` è vera se la richiesta porta l'intestazione `X-Aggiornamento-Automatico: true`, cioè
 * una rilettura fatta dalla pagina da sola, non un'azione dell'utente (RNF-SIC-02).
 */
export type Chiamata = {
  metodo: string;
  percorso: string;
  ricerca: string;
  corpo: unknown;
  automatica: boolean;
};

export type ReteProva = {
  /** Tutte le chiamate ricevute, nell'ordine di arrivo. */
  readonly chiamate: Chiamata[];
  /** Chiamate con chiave "METODO /api/percorso", es. "POST /api/account/accesso". */
  di(chiave: string): Chiamata[];
};

/** Risposte di default: il visitatore non è autenticato e i servizi rispondono. */
export const risposteDefault: Record<string, Copione> = {
  "GET /api/stato": {
    stato: 200,
    corpo: {
      base_dati: { risponde: true },
      ollama: { risponde: true, modelli_mancanti: [] },
    },
  },
  "GET /api/account/corrente": {
    stato: 401,
    corpo: {
      errore: { codice: "NON_AUTENTICATO", messaggio: "Accedi per continuare.", campo: null },
    },
  },
};

// Chiamate senza risposta nella mappa del test corrente: il test fallisce in afterEach.
let sconosciute: string[] = [];

/**
 * Sostituisce solo `fetch`: restituisce Response reali secondo la mappa "METODO /api/percorso".
 * Le chiavi della mappa sovrascrivono le risposte di default. Una chiamata non prevista fa
 * fallire il test con un messaggio che la nomina.
 */
export function simulaRete(mappa: Record<string, Copione> = {}): ReteProva {
  const copione: Record<string, Copione> = { ...risposteDefault, ...mappa };
  const chiamate: Chiamata[] = [];
  const conteggi = new Map<string, number>();
  sconosciute = [];

  const fetchFinto = async (input: string | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input), "http://prova.local");
    const metodo = (init?.method ?? "GET").toUpperCase();
    const chiave = `${metodo} ${url.pathname}`;
    const corpo: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    const automatica = new Headers(init?.headers).get("X-Aggiornamento-Automatico") === "true";
    chiamate.push({ metodo, percorso: url.pathname, ricerca: url.search, corpo, automatica });

    const esito = copione[chiave];
    if (esito === undefined) {
      sconosciute.push(chiave);
      throw new Error(
        `Chiamata non prevista: ${chiave}. Aggiungila alla mappa passata a simulaRete o controlla la pagina.`,
      );
    }
    const indice = conteggi.get(chiave) ?? 0;
    conteggi.set(chiave, indice + 1);
    return risolvi(scegli(esito, indice), url);
  };

  vi.stubGlobal("fetch", fetchFinto);

  return {
    chiamate,
    di: (chiave) =>
      chiamate.filter((chiamata) => `${chiamata.metodo} ${chiamata.percorso}` === chiave),
  };
}

function scegli(esito: Copione, indice: number): Esito {
  if (!Array.isArray(esito)) {
    return esito;
  }
  const scelto = esito[Math.min(indice, esito.length - 1)];
  if (scelto === undefined) {
    throw new Error("Sequenza di risposte finte vuota");
  }
  return scelto;
}

async function risolvi(esito: Esito, url: URL): Promise<Response> {
  if (esito instanceof Error) {
    throw esito;
  }
  const risposta = typeof esito === "function" ? await esito(url) : esito;
  if (risposta.corpo === undefined || risposta.stato === 204) {
    return new Response(null, { status: risposta.stato });
  }
  if (typeof risposta.corpo === "string") {
    return new Response(risposta.corpo, {
      status: risposta.stato,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
  return new Response(JSON.stringify(risposta.corpo), {
    status: risposta.stato,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  if (sconosciute.length > 0) {
    const elenco = sconosciute.join(", ");
    sconosciute = [];
    throw new Error(`Chiamate di rete non previste durante il test: ${elenco}`);
  }
});
