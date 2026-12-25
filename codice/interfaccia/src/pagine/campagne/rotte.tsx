import "../../stili/campagne.css";
import type { RottaPagina } from "../../rotte";
import { RichiedeAccesso } from "../../sessione/RichiedeAccesso";
import { Campagna } from "./Campagna";
import { NuovaCampagna } from "./NuovaCampagna";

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
];
