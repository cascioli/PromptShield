import type { Page, Route } from "@playwright/test";

/** Lascia senza risposta le chiamate all'API: la pagina resta in caricamento. */
export async function senzaRisposta(pagina: Page, percorso: string | RegExp): Promise<void> {
  await pagina.route(indirizzo(percorso), () => {});
}

/** Risponde con un errore nella forma dell'API (RNF-USA-06: causa e azione possibile). */
export async function conErrore(
  pagina: Page,
  percorso: string | RegExp,
  messaggio = "Il servizio non risponde. Riprova tra qualche minuto.",
  stato = 503,
): Promise<void> {
  const errore = { codice: "SERVIZIO_NON_DISPONIBILE", messaggio, campo: null };
  await pagina.route(indirizzo(percorso), (rotta) =>
    rotta.fulfill({ status: stato, json: { errore } }),
  );
}

/** Fa passare la risposta vera dopo averne cambiato alcuni valori. */
export async function conModifica<T>(
  pagina: Page,
  percorso: string | RegExp,
  modifica: (corpo: T) => T,
): Promise<void> {
  await pagina.route(indirizzo(percorso), async (rotta: Route) => {
    const risposta = await rotta.fetch();
    await rotta.fulfill({ response: risposta, json: modifica(await risposta.json()) });
  });
}

/** "/bersagli" indica solo `/api/bersagli`, con o senza parametri. */
function indirizzo(percorso: string | RegExp): RegExp {
  if (percorso instanceof RegExp) return percorso;
  return new RegExp(`/api${percorso.replaceAll("/", "\\/")}(\\?|$)`);
}
