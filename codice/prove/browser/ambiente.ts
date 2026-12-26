import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

/** Valori di codice/.env, lo stesso file con cui è avviato lo stack. */
const FILE = join(import.meta.dirname, "../../.env");
const valori = new Map(
  (existsSync(FILE) ? readFileSync(FILE, "utf8") : "")
    .split("\n")
    .filter((riga) => /^[A-Z_]+=/.test(riga))
    .map((riga) => {
      const taglio = riga.indexOf("=");
      return [riga.slice(0, taglio), riga.slice(taglio + 1).replace(/^(['"])(.*)\1$/, "$2")];
    }),
);

function leggi(nome: string, predefinito?: string): string {
  const valore = valori.get(nome) || predefinito;
  if (!valore) throw new Error(`Manca ${nome} in ${FILE}`);
  return valore;
}

export const INDIRIZZO = `https://${leggi("NOME_HOST", "localhost")}:${leggi("PORTA_HTTPS", "443")}`;
export const AMMINISTRATORE = {
  email: leggi("AMMINISTRATORE_EMAIL"),
  password: leggi("AMMINISTRATORE_PASSWORD"),
};
