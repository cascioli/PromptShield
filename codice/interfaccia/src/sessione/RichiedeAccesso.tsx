import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { useSessione } from "./SessioneUtente";

export function RichiedeAccesso({ children }: { children: ReactNode }) {
  const { stato } = useSessione();
  if (stato === "attesa") {
    return <p role="status">Caricamento…</p>;
  }
  if (stato === "anonimo") {
    return <Navigate to="/accesso" replace />;
  }
  return children;
}
