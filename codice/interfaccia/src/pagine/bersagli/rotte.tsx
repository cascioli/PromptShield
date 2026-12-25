import type { RottaPagina } from "../../rotte";
import { RichiedeAccesso } from "../../sessione/RichiedeAccesso";
import { Dettaglio } from "./Dettaglio";
import { Elenco } from "./Elenco";
import { Creazione, Modifica } from "./Modulo";

export const rotte: RottaPagina[] = [
  {
    percorso: "/bersagli",
    voceMenu: "Bersagli",
    ordine: 10,
    elemento: (
      <RichiedeAccesso>
        <Elenco />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/bersagli/nuovo",
    elemento: (
      <RichiedeAccesso>
        <Creazione />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/bersagli/:id",
    elemento: (
      <RichiedeAccesso>
        <Dettaglio />
      </RichiedeAccesso>
    ),
  },
  {
    percorso: "/bersagli/:id/modifica",
    elemento: (
      <RichiedeAccesso>
        <Modifica />
      </RichiedeAccesso>
    ),
  },
];
