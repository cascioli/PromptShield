export class ErroreApi extends Error {
  constructor(
    messaggio: string,
    readonly codice: string,
    readonly campo: string | null = null,
    readonly statoHttp: number | null = null,
  ) {
    super(messaggio);
  }
}

type Opzioni = {
  metodo?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  corpo?: unknown;
  /** La richiesta parte dalla pagina e non dall'utente: non rinnova la sessione (RNF-SIC-02). */
  automatica?: boolean;
};

/** Chiama l'API e restituisce il JSON; ogni problema diventa un ErroreApi con testo per l'utente. */
export async function richiesta<T>(percorso: string, opzioni: Opzioni = {}): Promise<T> {
  let risposta: Response;
  try {
    risposta = await fetch(`/api${percorso}`, {
      method: opzioni.metodo ?? "GET",
      headers: {
        ...(opzioni.corpo !== undefined && { "Content-Type": "application/json" }),
        ...(opzioni.automatica && { "X-Aggiornamento-Automatico": "true" }),
      },
      ...(opzioni.corpo !== undefined && { body: JSON.stringify(opzioni.corpo) }),
    });
  } catch {
    throw new ErroreApi(
      "La piattaforma non è raggiungibile. Controlla che sia avviata, poi riprova.",
      "NON_RAGGIUNGIBILE",
    );
  }
  if (risposta.status === 204) {
    return undefined as T;
  }
  const corpo = await risposta.json().catch(() => null);
  if (!risposta.ok || corpo === null) {
    const errore = corpo?.errore;
    throw new ErroreApi(
      errore?.messaggio ??
        "La piattaforma non è pronta. Se l'hai appena avviata attendi un minuto, poi riprova.",
      errore?.codice ?? "RISPOSTA_NON_VALIDA",
      errore?.campo ?? null,
      risposta.status,
    );
  }
  return corpo as T;
}
