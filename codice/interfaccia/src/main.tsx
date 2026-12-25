import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { Applicazione } from "./Applicazione";
import "./stili/base.css";
import "./stili/moduli.css";
import "./stili/bersagli.css";

const radice = document.getElementById("radice");
if (!radice) {
  throw new Error("Elemento #radice assente in index.html");
}
createRoot(radice).render(
  <StrictMode>
    <BrowserRouter>
      <Applicazione />
    </BrowserRouter>
  </StrictMode>,
);
