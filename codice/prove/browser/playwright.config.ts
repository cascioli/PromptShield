import { defineConfig, devices } from "@playwright/test";
import { INDIRIZZO } from "./ambiente";

/** Prove dal browser sullo stack Docker Compose già avviato con prove/browser/compose.yaml. */
export default defineConfig({
  testDir: ".",
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["json", { outputFile: "test-results/esito.json" }]],
  use: {
    baseURL: INDIRIZZO,
    // Il certificato è emesso dall'autorità locale di Caddy
    ignoreHTTPSErrors: true,
    locale: "it-IT",
    timezoneId: "Europe/Rome",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  // Chromium, Firefox e WebKit sono quelli di Playwright; `chrome` e `msedge` sono Google Chrome e
  // Microsoft Edge installati sul computer: se mancano, si sceglie che cosa provare con --project.
  projects: [
    { name: "preparazione", testMatch: "*.prepara.ts" },
    {
      name: "chromium",
      dependencies: ["preparazione"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "firefox",
      testMatch: ["flusso.spec.ts", "telefono.spec.ts"],
      dependencies: ["preparazione"],
      use: { ...devices["Desktop Firefox"] },
    },
    {
      name: "webkit",
      testMatch: ["flusso.spec.ts", "telefono.spec.ts"],
      dependencies: ["preparazione"],
      use: { ...devices["Desktop Safari"] },
    },
    ...(["chrome", "msedge"] as const).map((prodotto) => ({
      name: prodotto,
      testMatch: ["flusso.spec.ts", "telefono.spec.ts"],
      dependencies: ["preparazione"],
      use: { ...devices["Desktop Chrome"], channel: prodotto },
    })),
  ],
});
