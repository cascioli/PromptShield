import { useCallback, useEffect, useRef } from "react";

/**
 * Porta il fuoco su un elemento che cambia o compare dopo un'azione: la funzione restituita ne
 * prende il `data-fuoco`, e il fuoco si sposta appena l'elemento c'è ed è attivo.
 */
export function useFuoco() {
  const attesa = useRef<string | null>(null);

  useEffect(() => {
    if (attesa.current === null) return;
    const elemento = document.querySelector<HTMLElement>(`[data-fuoco="${attesa.current}"]`);
    elemento?.focus();
    // Un pulsante ancora disabilitato rifiuta il fuoco: si riprova al render che lo riabilita
    if (elemento && document.activeElement === elemento) attesa.current = null;
  });

  return useCallback((chiave: string) => {
    attesa.current = chiave;
  }, []);
}
