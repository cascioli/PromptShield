import type { RottaPagina } from "../../rotte";
import { Accesso } from "./Accesso";
import { Informativa } from "./Informativa";
import { Registrazione } from "./Registrazione";
import { Termini } from "./Termini";

export const rotte: RottaPagina[] = [
  { percorso: "/registrazione", elemento: <Registrazione /> },
  { percorso: "/accesso", elemento: <Accesso /> },
  { percorso: "/termini", elemento: <Termini /> },
  { percorso: "/informativa", elemento: <Informativa /> },
];
