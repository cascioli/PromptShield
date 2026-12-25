import { NavLink, Route, Routes } from "react-router";
import { PaginaNonTrovata } from "./componenti/PaginaNonTrovata";
import { rotte } from "./rotte";

const menu = rotte
  .filter((rotta) => rotta.voceMenu)
  .sort((a, b) => (a.ordine ?? 0) - (b.ordine ?? 0));

export function Applicazione() {
  return (
    <>
      <a className="salta" href="#contenuto">
        Vai al contenuto
      </a>
      <header className="testata">
        <NavLink className="testata-marchio" to="/">
          PromptShield
        </NavLink>
        <nav aria-label="Menu principale">
          <ul className="testata-menu">
            {menu.map((rotta) => (
              <li key={rotta.percorso}>
                <NavLink to={rotta.percorso}>{rotta.voceMenu}</NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main id="contenuto" tabIndex={-1}>
        <Routes>
          {rotte.map((rotta) => (
            <Route key={rotta.percorso} path={rotta.percorso} element={rotta.elemento} />
          ))}
          <Route path="*" element={<PaginaNonTrovata />} />
        </Routes>
      </main>
    </>
  );
}
