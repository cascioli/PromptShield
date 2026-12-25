import type { RottaPagina } from "../../rotte";
import { RichiedeAccesso } from "../../sessione/RichiedeAccesso";
import { Accesso } from "./Accesso";
import { Account } from "./Account";
import { Informativa } from "./Informativa";
import { RecuperaPassword } from "./RecuperaPassword";
import { Registrazione } from "./Registrazione";
import { ReimpostaPassword } from "./ReimpostaPassword";
import { Termini } from "./Termini";

export const rotte: RottaPagina[] = [
  { percorso: "/registrazione", elemento: <Registrazione /> },
  { percorso: "/accesso", elemento: <Accesso /> },
  { percorso: "/recupera-password", elemento: <RecuperaPassword /> },
  { percorso: "/reimposta-password", elemento: <ReimpostaPassword /> },
  {
    percorso: "/account",
    elemento: (
      <RichiedeAccesso>
        <Account />
      </RichiedeAccesso>
    ),
  },
  { percorso: "/termini", elemento: <Termini /> },
  { percorso: "/informativa", elemento: <Informativa /> },
];
