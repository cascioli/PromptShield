import { useState } from "react";
import { ErroreApi } from "../../api/richiesta";

type Problema = { campo: string | null; messaggio: string };

/**
 * Invio di un modulo. `campi` sono i nomi che il modulo mostra: un errore dell'API su uno di loro, o
 * su una sua parte (`campo.0`), va accanto al campo; ogni altro errore è generale.
 */
export function useInvio(campi: readonly string[] = []) {
  const [inCorso, setInCorso] = useState(false);
  const [problema, setProblema] = useState<Problema | null>(null);

  async function invia(azione: () => Promise<void>) {
    setProblema(null);
    setInCorso(true);
    try {
      await azione();
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setProblema({ campo: errore.campo, messaggio: errore.message });
    } finally {
      setInCorso(false);
    }
  }

  function erroreDi(campo: string): string | undefined {
    const suo = problema?.campo === campo || problema?.campo?.startsWith(`${campo}.`);
    return suo ? problema?.messaggio : undefined;
  }

  return {
    invia,
    inCorso,
    problema,
    erroreDi,
    erroreGenerale: campi.some(erroreDi) ? undefined : problema?.messaggio,
  };
}
