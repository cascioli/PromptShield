import { useEffect, useState } from "react";
import { ErroreApi } from "./richiesta";
import { useRichiesta } from "./useRichiesta";

/** Intervallo tra la risposta di un aggiornamento e la richiesta successiva: sempre una alla volta. */
const INTERVALLO_MS = 3000;

/**
 * Legge `percorso` e lo rilegge finché `continua(dati)` è vero. Dopo un problema passeggero (rete,
 * errore 5xx) i dati già letti restano e l'aggiornamento riprende; un errore 4xx, per esempio 404,
 * non si risolve aspettando e lo ferma. `continua` deve essere una funzione stabile.
 */
export function useAggiornamento<T>(
  percorso: string,
  continua: (dati: T) => boolean,
): { dati: T | null; avviso: string | null } {
  const richiestaRiservata = useRichiesta();
  const [dati, setDati] = useState<T | null>(null);
  const [avviso, setAvviso] = useState<string | null>(null);

  // Lasciando la pagina (o cambiando percorso) il ciclo si ferma e la risposta in attesa è ignorata
  useEffect(() => {
    let annullata = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function aggiorna() {
      try {
        const letti = await richiestaRiservata<T>(percorso);
        if (annullata) return;
        setDati(letti);
        setAvviso(null);
        if (continua(letti)) timer = setTimeout(aggiorna, INTERVALLO_MS);
      } catch (errore) {
        if (!(errore instanceof ErroreApi)) throw errore;
        if (annullata) return;
        if (errore.statoHttp !== null && errore.statoHttp < 500) {
          setAvviso(errore.message);
          return;
        }
        setAvviso(`${errore.message} L'aggiornamento riprende da solo.`);
        timer = setTimeout(aggiorna, INTERVALLO_MS);
      }
    }

    aggiorna();
    return () => {
      annullata = true;
      clearTimeout(timer);
    };
  }, [richiestaRiservata, percorso, continua]);

  return { dati, avviso };
}
