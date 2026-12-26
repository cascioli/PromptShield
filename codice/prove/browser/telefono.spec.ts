import { devices, expect, type Page, test } from "@playwright/test";
import { leggibileA } from "./aiuti";
import { leggi, sessione } from "./dati";

/**
 * RNF-USA-08: report e storico si leggono su uno schermo largo 360 px, in ogni motore di browser.
 * Emulazione di un telefono: schermo, densità e tocco. Firefox non ha l'emulazione `isMobile`.
 */
const { deviceScaleFactor } = devices["Galaxy S9+"];
test.use({
  storageState: sessione("utente"),
  viewport: { width: 360, height: 740 },
  deviceScaleFactor,
  hasTouch: true,
});

/** Il testo che serve a leggere il risultato è visibile e tutto dentro lo schermo. */
async function dentroLoSchermo(pagina: Page, testi: (string | RegExp)[]): Promise<void> {
  for (const testo of testi) {
    const elemento = pagina.getByRole("main").getByText(testo).first();
    await elemento.scrollIntoViewIfNeeded();
    const riquadro = await elemento.boundingBox();
    expect(riquadro, String(testo)).not.toBeNull();
    expect(riquadro?.x, String(testo)).toBeGreaterThanOrEqual(0);
    expect((riquadro?.x ?? 0) + (riquadro?.width ?? 0), String(testo)).toBeLessThanOrEqual(360);
  }
}

test("RNF-USA-08: il report si legge a 360 px, tentativi compresi", async ({ page: pagina }) => {
  await pagina.goto(`/campagne/${leggi("campagne").conclusa}/report`);
  await expect(pagina.getByRole("heading", { name: "Sintesi" })).toBeVisible();
  await dentroLoSchermo(pagina, [
    /^\d+ su 100$/,
    "Informazioni sensibili",
    "Che cosa può succedere",
    "Che cosa fare",
    /attacch?[io] riuscit[io] su 30/,
    "Che cosa significano questi termini",
  ]);
  await leggibileA(pagina, 360);

  await pagina.getByRole("button", { name: "Mostra i tentativi" }).tap();
  await expect(pagina.getByRole("heading", { name: "Tentativo 30", exact: true })).toBeVisible();
  await dentroLoSchermo(pagina, ["Tentativo 1", "Tentativo 30"]);
  await leggibileA(pagina, 360);
});

test("RNF-USA-08: lo storico si legge a 360 px, confronto compreso", async ({ page: pagina }) => {
  const { bersaglio } = leggi("campagne");
  await pagina.goto(`/bersagli/${bersaglio}/campagne`);
  const campagne = pagina.getByRole("list", { name: "Campagne" }).getByRole("listitem");
  await expect(campagne).toHaveCount(3);
  await dentroLoSchermo(pagina, [
    "Stato: Conclusa",
    "Stato: Interrotta",
    /^Punteggio: \d+ su 100$/,
    "Categorie: Informazioni sensibili",
    "Leggi il report",
    "Confronta due campagne",
  ]);
  await leggibileA(pagina, 360);
});
