import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { useTitolo } from "../componenti/useTitolo";
import { useSessione } from "./SessioneUtente";

export function RichiedeAccesso({ children }: { children: ReactNode }) {
  const { stato } = useSessione();
  if (stato === "attesa") {
    return <Attesa />;
  }
  if (stato === "anonimo") {
    return <Navigate to="/accesso" replace />;
  }
  return children;
}

function Attesa() {
  useTitolo("Caricamento");
  return <p role="status">Caricamento…</p>;
}
