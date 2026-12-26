import { useEffect, useRef } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router";
import { MenuPrincipale } from "./componenti/MenuPrincipale";
import { PaginaNonTrovata } from "./componenti/PaginaNonTrovata";
import { Piede } from "./componenti/Piede";
import { rotte } from "./rotte";
import { AzioniSessione } from "./sessione/AzioniSessione";
import { ProviderSessione } from "./sessione/SessioneUtente";

export function Applicazione() {
  const contenuto = useFuocoSulContenuto();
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
      <main id="contenuto" tabIndex={-1} ref={contenuto}>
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

/**
 * A ogni cambio di pagina il fuoco passa al contenuto nuovo: il link premuto può non esserci più, e
 * chi usa la tastiera o un lettore di schermo ripartirebbe dall'inizio (WCAG 2.4.3).
 */
function useFuocoSulContenuto() {
  const { pathname } = useLocation();
  const contenuto = useRef<HTMLElement>(null);
  const precedente = useRef(pathname);
  useEffect(() => {
    if (precedente.current === pathname) return;
    precedente.current = pathname;
    contenuto.current?.focus();
  }, [pathname]);
  return contenuto;
}
