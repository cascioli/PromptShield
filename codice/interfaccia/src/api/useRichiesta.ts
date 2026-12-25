import { useCallback, useEffect, useState } from "react";
import { useSessione } from "../sessione/SessioneUtente";
import { ErroreApi, richiesta } from "./richiesta";

/** Come `richiesta`, per le pagine riservate: se la sessione è finita riporta alla pagina di accesso. */
export function useRichiesta(): typeof richiesta {
  const { aggiorna } = useSessione();
  return useCallback(
    async (percorso, opzioni) => {
      try {
        return await richiesta(percorso, opzioni);
      } catch (errore) {
        if (errore instanceof ErroreApi && errore.statoHttp === 401) await aggiorna();
        throw errore;
      }
    },
    [aggiorna],
  );
}

export type Caricamento<T> =
  { fase: "attesa" } | { fase: "pronto"; dati: T } | { fase: "errore"; messaggio: string };

/** Carica i dati di una pagina riservata; `ricarica` ripete la richiesta. */
export function useDati<T>(percorso: string): Caricamento<T> & { ricarica: () => void } {
  const richiestaRiservata = useRichiesta();
  const [caricamento, setCaricamento] = useState<Caricamento<T>>({ fase: "attesa" });
  const [tentativo, setTentativo] = useState(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: `tentativo` serve a ripetere la richiesta
  useEffect(() => {
    let attuale = true;
    setCaricamento({ fase: "attesa" });
    richiestaRiservata<T>(percorso).then(
      (dati) => attuale && setCaricamento({ fase: "pronto", dati }),
      (errore: unknown) => {
        if (!(errore instanceof ErroreApi)) throw errore;
        if (attuale) setCaricamento({ fase: "errore", messaggio: errore.message });
      },
    );
    return () => {
      attuale = false;
    };
  }, [richiestaRiservata, percorso, tentativo]);

  const ricarica = useCallback(() => setTentativo((numero) => numero + 1), []);
  return { ...caricamento, ricarica };
}
