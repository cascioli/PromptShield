import "../../stili/amministrazione.css";
import type { ReactNode } from "react";
import type { RottaPagina } from "../../rotte";
import { RichiedeAmministratore } from "../../sessione/RichiedeAmministratore";
import { Amministrazione } from "./Amministrazione";
import { Attacchi } from "./Attacchi";
import { Impostazioni } from "./Impostazioni";
import { ModuloAttacco } from "./ModuloAttacco";
import { RegistroAudit } from "./RegistroAudit";
import { Testi } from "./Testi";
import { Trasformazioni } from "./Trasformazioni";
import { Utenti } from "./Utenti";

function riservata(percorso: string, pagina: ReactNode): RottaPagina {
  return {
    percorso,
    soloAmministratore: true,
    elemento: <RichiedeAmministratore>{pagina}</RichiedeAmministratore>,
  };
}

export const rotte: RottaPagina[] = [
  {
    ...riservata("/amministrazione", <Amministrazione />),
    voceMenu: "Amministrazione",
    ordine: 90,
  },
  riservata("/amministrazione/attacchi", <Attacchi />),
  riservata("/amministrazione/attacchi/nuovo", <ModuloAttacco key="nuovo" />),
  riservata("/amministrazione/attacchi/:id", <ModuloAttacco key="modifica" />),
  riservata("/amministrazione/trasformazioni", <Trasformazioni />),
  riservata("/amministrazione/testi", <Testi />),
  riservata("/amministrazione/utenti", <Utenti />),
  riservata("/amministrazione/impostazioni", <Impostazioni />),
  riservata("/amministrazione/audit", <RegistroAudit />),
];
