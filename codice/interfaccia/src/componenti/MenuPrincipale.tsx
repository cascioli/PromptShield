import { NavLink } from "react-router";
import { rotte } from "../rotte";
import { useSessione } from "../sessione/SessioneUtente";

const voci = rotte
  .filter((rotta) => rotta.voceMenu)
  .sort((a, b) => (a.ordine ?? 0) - (b.ordine ?? 0));

/** Menu principale: le voci da amministratore compaiono solo se la sessione è di un amministratore. */
export function MenuPrincipale() {
  const { utente } = useSessione();
  const amministratore = utente?.ruolo === "AMMINISTRATORE";
  const visibili = voci.filter((rotta) => !rotta.soloAmministratore || amministratore);

  return (
    <nav aria-label="Menu principale">
      <ul className="testata-menu">
        {visibili.map((rotta) => (
          <li key={rotta.percorso}>
            <NavLink to={rotta.percorso}>{rotta.voceMenu}</NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
