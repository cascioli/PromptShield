import "../../stili/campagne.css";
import "../../stili/report.css";
import type { RottaPagina } from "../../rotte";
import { RichiedeAccesso } from "../../sessione/RichiedeAccesso";
import { Campagna } from "./Campagna";
import { NuovaCampagna } from "./NuovaCampagna";
import { Report } from "./Report";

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
];
