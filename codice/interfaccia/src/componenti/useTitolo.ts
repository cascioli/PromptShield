import { useEffect } from "react";

export function useTitolo(titolo: string) {
  useEffect(() => {
    document.title = `${titolo} - PromptShield`;
  }, [titolo]);
}
