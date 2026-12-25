import type { RottaPagina } from "../../rotte";
import { RichiedeAmministratore } from "../../sessione/RichiedeAmministratore";
import { Difese } from "./Difese";
import { Esperimenti } from "./Esperimenti";

export const rotte: RottaPagina[] = [
  {
    percorso: "/esperimenti",
    voceMenu: "Esperimenti",
    ordine: 80,
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Esperimenti />
      </RichiedeAmministratore>
    ),
  },
  {
    percorso: "/esperimenti/difese",
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Difese />
      </RichiedeAmministratore>
    ),
  },
];
