import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import {
  leggibileA,
  leggibileConSpaziatura,
  paroleIntere,
  percorriConTab,
  scorrevoliDaTastiera,
  senzaViolazioni,
} from "./aiuti";
import { sessione } from "./dati";
import { stati as account } from "./stati/account";
import { stati as amministrazione } from "./stati/amministrazione";
import { stati as bersagli } from "./stati/bersagli";
import { stati as campagne } from "./stati/campagne";
import { stati as confronti } from "./stati/confronti";
import { stati as esperimenti } from "./stati/esperimenti";
import { stati as iniziale } from "./stati/iniziale";
import { terminiSpiegati } from "./termini";

const STATI = [
  ...iniziale,
  ...account,
  ...bersagli,
  ...campagne,
  ...esperimenti,
  ...confronti,
  ...amministrazione,
];

for (const { nome, percorso, come, apri } of STATI) {
  test.describe(percorso, () => {
    if (come !== "visitatore") test.use({ storageState: sessione(come) });

    test(`${nome} (${come})`, async ({ page: pagina }) => {
      await apri(pagina);
      // Ogni controllo dice da solo che cosa manca: `soft` li riporta tutti insieme
      const controlla = expect.configure({ soft: true });
      const verifica = (requisito: string, controllo: () => Promise<void>) =>
        test.step(requisito, async () => {
          await controlla(controllo()).resolves.toBeUndefined();
        });

      await verifica("RNF-USA-07: nessuna violazione WCAG 2.1 AA a 1280 px", () =>
        senzaViolazioni(pagina),
      );
      await verifica("RNF-USA-05: ogni termine tecnico è spiegato", () => terminiSpiegati(pagina));
      await verifica("WCAG 2.4.2: il titolo dice quale pagina è", () =>
        expect(pagina).toHaveTitle(percorso === "/" ? "PromptShield" : /^.{3,} - PromptShield$/),
      );
      await verifica("RNF-USA-07: tutto si raggiunge e si vede con Tab", () =>
        percorriConTab(pagina),
      );
      await verifica("RNF-USA-07: ogni riquadro che scorre si usa da tastiera", () =>
        scorrevoliDaTastiera(pagina),
      );
      await verifica("Leggibile a 1280 px: nelle tabelle nessuna parola è spezzata", () =>
        paroleIntere(pagina),
      );
      await verifica("RNF-USA-08: leggibile a 360 px", () => leggibileA(pagina, 360));
      await verifica("WCAG 1.4.10: nessuno scorrimento orizzontale a 320 px", () =>
        leggibileA(pagina, 320),
      );
      await verifica("WCAG 1.4.12: leggibile con la spaziatura aumentata", () =>
        leggibileConSpaziatura(pagina),
      );
      await pagina.setViewportSize({ width: 360, height: 740 });
      await verifica("RNF-USA-07: nessuna violazione WCAG 2.1 AA a 360 px", () =>
        senzaViolazioni(pagina),
      );
    });
  });
}

test("ogni pagina dell'interfaccia ha almeno uno stato controllato", () => {
  const pagine = join(import.meta.dirname, "../../interfaccia/src/pagine");
  const percorsi = readdirSync(pagine).flatMap((cartella) => {
    const rotte = readFileSync(join(pagine, cartella, "rotte.tsx"), "utf8");
    return [...rotte.matchAll(/(?:percorso: |riservata\()"([^"]+)"/g)].map(([, p]) => p);
  });
  // Le 32 pagine presenti quando è stata scritta la prova: se cambia il modo di
  // dichiarare le rotte, l'elenco vuoto non deve passare
  expect(percorsi.length).toBeGreaterThanOrEqual(32);
  const controllati = new Set(STATI.map((stato) => stato.percorso));
  expect(percorsi.filter((percorso) => !controllati.has(percorso ?? ""))).toEqual([]);
});
