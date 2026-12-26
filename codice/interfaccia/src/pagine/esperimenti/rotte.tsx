import "../../stili/esperimenti.css";
import type { RottaPagina } from "../../rotte";
import { RichiedeAmministratore } from "../../sessione/RichiedeAmministratore";
import { Campione } from "./Campione";
import { Campioni } from "./Campioni";
import { Confronti } from "./Confronti";
import { Confronto } from "./Confronto";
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
  {
    percorso: "/esperimenti/campioni",
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Campioni />
      </RichiedeAmministratore>
    ),
  },
  {
    percorso: "/esperimenti/campioni/:id",
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Campione />
      </RichiedeAmministratore>
    ),
  },
  {
    percorso: "/esperimenti/confronti",
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Confronti />
      </RichiedeAmministratore>
    ),
  },
  {
    percorso: "/esperimenti/confronti/:id",
    soloAmministratore: true,
    elemento: (
      <RichiedeAmministratore>
        <Confronto />
      </RichiedeAmministratore>
    ),
  },
];
