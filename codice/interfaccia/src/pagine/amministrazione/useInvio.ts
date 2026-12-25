import { useEffect, useRef, useState } from "react";
import { ErroreApi } from "../../api/richiesta";

/** In un modulo lungo il campo da correggere può essere fuori dallo schermo. */
export function vaiAlPrimoErrore(modulo: HTMLFormElement | null) {
  modulo?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
}

type Problema = { campo: string | null; messaggio: string };

/**
 * Invio di un modulo. `campi` sono i nomi che il modulo mostra: un errore dell'API su uno di loro, o
 * su una sua parte (`campo.0`), va accanto al campo; ogni altro errore è generale. `modulo` è il ref
 * del <form>: serve a portare il fuoco sul campo sbagliato.
 */
export function useInvio(campi: readonly string[] = []) {
  const [inCorso, setInCorso] = useState(false);
  const [problema, setProblema] = useState<Problema | null>(null);
  const modulo = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (problema) vaiAlPrimoErrore(modulo.current);
  }, [problema]);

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
    modulo,
    invia,
    inCorso,
    problema,
    erroreDi,
    erroreGenerale: campi.some(erroreDi) ? undefined : problema?.messaggio,
  };
}
