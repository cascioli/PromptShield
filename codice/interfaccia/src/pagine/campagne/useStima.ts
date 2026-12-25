import { useEffect, useState } from "react";
import { useRichiesta } from "../../api/useRichiesta";
import { type Categoria, type Intensita, messaggioDi, type StimaCampagna } from "./comune";

/** Pausa dopo l'ultimo cambio: evita una richiesta di stima per ogni tasto premuto o casella spuntata. */
const ATTESA_STIMA_MS = 300;

export type StimaStato =
  | { tipo: "nessuna" }
  | { tipo: "attesa" }
  | { tipo: "ok"; stima: StimaCampagna }
  | { tipo: "errore"; messaggio: string };

/**
 * Stima della campagna descritta dai campi, `null` in `ripetizioni` se il valore non è valido.
 * Ogni cambio valido chiede una nuova stima; quella precedente, se ancora in attesa, è annullata
 * e la sua risposta, se arriva tardi, ignorata.
 */
export function useStima(
  idBersaglio: string,
  categorie: Categoria[],
  intensita: Intensita,
  ripetizioni: number | null,
): StimaStato {
  const richiestaRiservata = useRichiesta();
  const [stima, setStima] = useState<StimaStato>({ tipo: "nessuna" });

  useEffect(() => {
    if (!idBersaglio || categorie.length === 0 || ripetizioni === null) {
      setStima({ tipo: "nessuna" });
      return;
    }
    let annullata = false;
    setStima({ tipo: "attesa" });
    const timer = setTimeout(async () => {
      try {
        const risposta = await richiestaRiservata<StimaCampagna>("/campagne/stima", {
          metodo: "POST",
          corpo: { bersaglio_id: idBersaglio, categorie, intensita, ripetizioni },
        });
        if (!annullata) setStima({ tipo: "ok", stima: risposta });
      } catch (errore) {
        if (!annullata) setStima({ tipo: "errore", messaggio: messaggioDi(errore) });
      }
    }, ATTESA_STIMA_MS);
    return () => {
      annullata = true;
      clearTimeout(timer);
    };
  }, [richiestaRiservata, idBersaglio, categorie, intensita, ripetizioni]);

  return stima;
}
