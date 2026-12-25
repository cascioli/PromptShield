import { useRef, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useRichiesta } from "../../api/useRichiesta";
import type { Bersaglio, EsitoVerificaDominio, VerificaDominio } from "./tipi";

type Stato =
  | { fase: "fermo" }
  | { fase: "in-corso"; messaggio: string }
  | { fase: "riuscita"; messaggio: string }
  | { fase: "errore"; messaggio: string };

export function ControlloDominio({ bersaglio }: { bersaglio: Bersaglio }) {
  const richiestaRiservata = useRichiesta();
  const [verifica, setVerifica] = useState(bersaglio.verifica_dominio);
  const [stato, setStato] = useState<Stato>({ fase: "fermo" });
  const titolo = useRef<HTMLHeadingElement>(null);

  /** Al posto del pulsante premuto compare altro: senza questo il fuoco tornerebbe a inizio pagina. */
  function mostra(nuova: VerificaDominio) {
    setVerifica(nuova);
    titolo.current?.focus();
  }

  async function esegui(messaggio: string, azione: () => Promise<Stato>) {
    setStato({ fase: "in-corso", messaggio });
    try {
      setStato(await azione());
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setStato({ fase: "errore", messaggio: errore.message });
    }
  }

  function generaCodice() {
    return esegui("Creazione del codice in corso…", async () => {
      mostra(
        await richiestaRiservata<VerificaDominio>(`/bersagli/${bersaglio.id}/codice-verifica`, {
          metodo: "POST",
        }),
      );
      return { fase: "fermo" };
    });
  }

  function verificaDominio(attuale: VerificaDominio) {
    return esegui("Verifica in corso…", async () => {
      const esito = await richiestaRiservata<EsitoVerificaDominio>(
        `/bersagli/${bersaglio.id}/verifica-dominio`,
        { metodo: "POST" },
      );
      if (!esito.riuscita) return { fase: "errore", messaggio: esito.messaggio };
      mostra({ ...attuale, verificata_il: esito.verificata_il });
      return { fase: "riuscita", messaggio: esito.messaggio };
    });
  }

  const inCorso = stato.fase === "in-corso";

  return (
    <section aria-labelledby="titolo-dominio">
      <h2 id="titolo-dominio" ref={titolo} tabIndex={-1}>
        Controllo del dominio (facoltativo)
      </h2>
      <p>
        Pubblicare un codice sul dominio serve a dimostrare che il chatbot è tuo. Questo controllo
        non è richiesto per le campagne.
      </p>

      {verifica === null && (
        <button type="button" onClick={generaCodice} disabled={inCorso}>
          Genera il codice
        </button>
      )}
      {verifica !== null && verifica.verificata_il === null && (
        <>
          <p>Pubblica questo codice, da solo, in una pagina di testo:</p>
          <pre className="testo-grezzo">{verifica.codice}</pre>
          <p>La pagina deve rispondere a questo indirizzo:</p>
          <p className="testo-grezzo">{verifica.url}</p>
          <div className="azioni">
            <button type="button" onClick={() => verificaDominio(verifica)} disabled={inCorso}>
              Verifica il dominio
            </button>
            <button type="button" className="secondario" onClick={generaCodice} disabled={inCorso}>
              Genera un nuovo codice
            </button>
          </div>
        </>
      )}

      {stato.fase === "in-corso" && <p role="status">{stato.messaggio}</p>}
      {verifica !== null && verifica.verificata_il !== null && (
        <p role="status">
          {stato.fase === "riuscita" && `${stato.messaggio} `}
          Dominio {verifica.dominio} verificato il{" "}
          {new Date(verifica.verificata_il).toLocaleDateString("it-IT")}.
        </p>
      )}
      {stato.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{stato.messaggio}</p>
        </div>
      )}
    </section>
  );
}
