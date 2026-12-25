import { NavLink, Route, Routes } from "react-router";
import { MenuPrincipale } from "./componenti/MenuPrincipale";
import { PaginaNonTrovata } from "./componenti/PaginaNonTrovata";
import { Piede } from "./componenti/Piede";
import { rotte } from "./rotte";
import { AzioniSessione } from "./sessione/AzioniSessione";
import { ProviderSessione } from "./sessione/SessioneUtente";

export function Applicazione() {
  return (
    <ProviderSessione>
      <a className="salta" href="#contenuto">
        Vai al contenuto
      </a>
      <header className="testata">
        <NavLink className="testata-marchio" to="/">
          PromptShield
        </NavLink>
        <MenuPrincipale />
        <AzioniSessione />
      </header>
      <main id="contenuto" tabIndex={-1}>
        <Routes>
          {rotte.map((rotta) => (
            <Route key={rotta.percorso} path={rotta.percorso} element={rotta.elemento} />
          ))}
          <Route path="*" element={<PaginaNonTrovata />} />
        </Routes>
      </main>
      <Piede />
    </ProviderSessione>
  );
}
