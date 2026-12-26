import { Link } from "react-router";
import { useTitolo } from "./useTitolo";

export function PaginaNonTrovata() {
  useTitolo("Pagina non trovata");
  return (
    <>
      <h1>Pagina non trovata</h1>
      <p>
        L'indirizzo non corrisponde a nessuna pagina. Torna alla <Link to="/">pagina iniziale</Link>
        .
      </p>
    </>
  );
}
