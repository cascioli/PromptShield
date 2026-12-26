import "../../stili/campagne.css";
import "../../stili/report.css";
import type { RottaPagina } from "../../rotte";
import { RichiedeAccesso } from "../../sessione/RichiedeAccesso";
import { Campagna } from "./Campagna";
import { Confronto } from "./Confronto";
import { NuovaCampagna } from "./NuovaCampagna";
import { Report } from "./Report";
import { Storico } from "./Storico";

export const rotte: RottaPagina[] = [
  {
    percorso: "/campagne/nuova",
    elemento: (
      <RichiedeAccesso>
        <NuovaCampagna />
      </RichiedeAccesso>
    ),
    voceMenu: "Nuova campagna",
    ordine: 30,
  },
  {
    percorso: "/campagne/:id",
    elemento: (
      <RichiedeAccesso>
        <Campagna />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/campagne/:id/report",
    elemento: (
      <RichiedeAccesso>
        <Report />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/campagne/:id/confronto",
    elemento: (
      <RichiedeAccesso>
        <Confronto />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/bersagli/:id/campagne",
    elemento: (
      <RichiedeAccesso>
        <Storico />
      </RichiedeAccesso>
    ),
  },
];
