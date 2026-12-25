import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { ErroreApi, richiesta } from "../api/richiesta";

export type Utente = {
  id: string;
  email: string;
  ruolo: "UTENTE" | "AMMINISTRATORE";
};

type ValoreSessione = {
  stato: "attesa" | "anonimo" | "autenticato";
  utente: Utente | null;
  aggiorna: () => Promise<void>;
  esci: () => Promise<void>;
};

const SessioneContesto = createContext<ValoreSessione | null>(null);

export function ProviderSessione({ children }: { children: ReactNode }) {
  const [stato, setStato] = useState<ValoreSessione["stato"]>("attesa");
  const [utente, setUtente] = useState<Utente | null>(null);

  const aggiorna = useCallback(async () => {
    try {
      setUtente(await richiesta<Utente>("/account/corrente"));
      setStato("autenticato");
    } catch {
      setUtente(null);
      setStato("anonimo");
    }
  }, []);

  const esci = useCallback(async () => {
    try {
      await richiesta("/account/uscita", { metodo: "POST" });
    } catch (errore) {
      // Con 401 la sessione è già finita; negli altri casi è ancora aperta e va detto
      if (!(errore instanceof ErroreApi) || errore.statoHttp !== 401) throw errore;
    }
    setUtente(null);
    setStato("anonimo");
  }, []);

  useEffect(() => {
    aggiorna();
  }, [aggiorna]);

  const valore = useMemo(
    () => ({ stato, utente, aggiorna, esci }),
    [stato, utente, aggiorna, esci],
  );

  return <SessioneContesto.Provider value={valore}>{children}</SessioneContesto.Provider>;
}

export function useSessione(): ValoreSessione {
  const valore = useContext(SessioneContesto);
  if (valore === null) {
    throw new Error("useSessione va usato dentro ProviderSessione");
  }
  return valore;
}
