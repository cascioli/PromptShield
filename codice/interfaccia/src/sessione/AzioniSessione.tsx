import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErroreApi } from "../api/richiesta";
import { useSessione } from "./SessioneUtente";

export function AzioniSessione() {
  const { stato, utente, esci } = useSessione();
  const navigate = useNavigate();
  const [avviso, setAvviso] = useState<string | null>(null);

  async function uscita() {
    setAvviso(null);
    try {
      await esci();
      navigate("/accesso");
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setAvviso(errore.message);
    }
  }

  if (stato === "anonimo") {
    return (
      <div className="testata-azioni">
        <Link to="/accesso">Accedi</Link>
        <Link to="/registrazione">Registrati</Link>
      </div>
    );
  }
  if (stato === "autenticato" && utente !== null) {
    return (
      <div className="testata-azioni">
        <Link to="/account">{utente.email}</Link>
        <button type="button" onClick={uscita}>
          Esci
        </button>
        {avviso && (
          <p className="testata-avviso" role="alert">
            {avviso}
          </p>
        )}
      </div>
    );
  }
  return null;
}
