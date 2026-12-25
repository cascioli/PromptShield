import type { ReactNode } from "react";
import { Link } from "react-router";
import { useTitolo } from "../../componenti/useTitolo";

type Props = { titolo: string; sommario?: ReactNode; children: ReactNode };

/** Cornice delle pagine sotto /amministrazione: ritorno all'elenco, titolo e spiegazione. */
export function Sottopagina({ titolo, sommario, children }: Props) {
  useTitolo(titolo);
  return (
    <article className="amministrazione">
      <p>
        <Link to="/amministrazione">Torna all'amministrazione</Link>
      </p>
      <h1>{titolo}</h1>
      {sommario && <p className="sommario">{sommario}</p>}
      {children}
    </article>
  );
}
