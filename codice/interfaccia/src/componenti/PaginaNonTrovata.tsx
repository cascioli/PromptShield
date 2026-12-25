import { Link } from "react-router";

export function PaginaNonTrovata() {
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
