import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Vitest non espone i globali: la pulizia del DOM tra un test e l'altro va dichiarata qui.
afterEach(() => {
  cleanup();
});
