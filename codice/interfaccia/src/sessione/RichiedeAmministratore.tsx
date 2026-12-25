import type { ReactNode } from "react";
import { Link } from "react-router";
import { useTitolo } from "../componenti/useTitolo";
import { RichiedeAccesso } from "./RichiedeAccesso";
import { useSessione } from "./SessioneUtente";

/** Pagina riservata all'amministratore: senza sessione va all'accesso, a un utente normale mostra l'avviso. */
export function RichiedeAmministratore({ children }: { children: ReactNode }) {
  const { utente } = useSessione();
  return (
    <RichiedeAccesso>
      {utente?.ruolo === "AMMINISTRATORE" ? children : <PaginaRiservata />}
    </RichiedeAccesso>
  );
}

function PaginaRiservata() {
  useTitolo("Pagina riservata");
  return (
    <article>
      <h1>Pagina riservata</h1>
      <p>Questa pagina è riservata all'amministratore.</p>
      <p>
        <Link to="/" className="pulsante">
          Torna all'inizio
        </Link>
      </p>
    </article>
  );
}
