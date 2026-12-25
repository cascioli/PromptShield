import { useCallback, useEffect, useRef, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useRichiesta } from "../../api/useRichiesta";

/** Dimensione di una pagina dell'API: se la risposta ne ha tante, ce ne sono altre. */
const DIMENSIONE_PAGINA = 50;

export type ErrorePagina = { campo: string | null; messaggio: string };

type Opzioni<T> = {
  /** Costante: cambiarlo a ogni render ricaricherebbe la lista. */
  percorso: string;
  /** Valore di `dopo` ricavato dall'ultima voce ricevuta. Costante, fuori dal componente. */
  cursore: (ultimo: T) => string;
};

/** I filtri vuoti non partono; `dopo` compare solo nelle pagine successive alla prima. */
function query(filtri: Record<string, string>, dopo?: string): string {
  const parametri = new URLSearchParams();
  for (const [nome, valore] of Object.entries(filtri)) {
    const pulito = valore.trim();
    if (pulito !== "") parametri.set(nome, pulito);
  }
  if (dopo !== undefined) parametri.set("dopo", dopo);
  const testo = parametri.toString();
  return testo === "" ? "" : `?${testo}`;
}

/**
 * Elenco a pagine con cursore. `applica` riparte da capo con i filtri dati, anche se sono gli
 * stessi; `caricaAltri` aggiunge la pagina successiva. La risposta di una richiesta superata
 * viene ignorata.
 */
export function usePagine<T extends { id: string }>({ percorso, cursore }: Opzioni<T>) {
  const richiestaRiservata = useRichiesta();
  const [elementi, setElementi] = useState<T[]>([]);
  const [fase, setFase] = useState<"attesa" | "pronto" | "errore">("attesa");
  const [altri, setAltri] = useState(false);
  const [caricandoAltri, setCaricandoAltri] = useState(false);
  const [errore, setErrore] = useState<ErrorePagina | null>(null);
  const [primoNuovo, setPrimoNuovo] = useState<number | null>(null);
  const generazione = useRef(0);
  const elementiRef = useRef<T[]>([]);
  const filtriRef = useRef<Record<string, string>>({});
  const ultimaFallita = useRef<"prima" | "altri">("prima");

  const applica = useCallback(
    async (filtri: Record<string, string>) => {
      const numero = ++generazione.current;
      filtriRef.current = filtri;
      elementiRef.current = [];
      setElementi([]);
      setFase("attesa");
      setAltri(false);
      setCaricandoAltri(false);
      setPrimoNuovo(null);
      setErrore(null);
      try {
        const dati = await richiestaRiservata<T[]>(`${percorso}${query(filtri)}`);
        if (numero !== generazione.current) return;
        elementiRef.current = dati;
        setElementi(dati);
        setAltri(dati.length === DIMENSIONE_PAGINA);
        setFase("pronto");
      } catch (problema) {
        if (numero !== generazione.current) return;
        if (!(problema instanceof ErroreApi)) throw problema;
        ultimaFallita.current = "prima";
        setErrore({ campo: problema.campo, messaggio: problema.message });
        setFase("errore");
      }
    },
    [percorso, richiestaRiservata],
  );

  const caricaAltri = useCallback(async () => {
    const numero = generazione.current;
    const attuali = elementiRef.current;
    const ultimo = attuali.at(-1);
    if (ultimo === undefined) return;
    setCaricandoAltri(true);
    setErrore(null);
    try {
      const nuovi = await richiestaRiservata<T[]>(
        `${percorso}${query(filtriRef.current, cursore(ultimo))}`,
      );
      if (numero !== generazione.current) return;
      elementiRef.current = [...attuali, ...nuovi];
      setElementi(elementiRef.current);
      setPrimoNuovo(nuovi.length > 0 ? attuali.length : null);
      setAltri(nuovi.length === DIMENSIONE_PAGINA);
    } catch (problema) {
      if (numero !== generazione.current) return;
      if (!(problema instanceof ErroreApi)) throw problema;
      ultimaFallita.current = "altri";
      setErrore({ campo: problema.campo, messaggio: problema.message });
    } finally {
      setCaricandoAltri(false);
    }
  }, [percorso, cursore, richiestaRiservata]);

  const riprova = useCallback(
    () => (ultimaFallita.current === "altri" ? caricaAltri() : applica(filtriRef.current)),
    [applica, caricaAltri],
  );

  // Sostituisce una voce con la versione restituita dall'API, senza ricaricare la lista.
  const aggiornaElemento = useCallback((aggiornato: T) => {
    elementiRef.current = elementiRef.current.map((elemento) =>
      elemento.id === aggiornato.id ? aggiornato : elemento,
    );
    setElementi(elementiRef.current);
  }, []);

  useEffect(() => {
    applica({});
  }, [applica]);

  return {
    elementi,
    fase,
    errore,
    altri,
    caricandoAltri,
    /** Indice della prima voce aggiunta con "Mostra altri"; null se l'ultima lettura non ne ha aggiunte. */
    primoNuovo,
    applica,
    caricaAltri,
    riprova,
    aggiornaElemento,
  };
}
