import { useEffect, useRef, useState } from "react";
import { useRichiesta } from "../../api/useRichiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { type Utente, useSessione } from "../../sessione/SessioneUtente";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import { useInvio } from "./useInvio";
import { usePagine } from "./usePagine";

type UtenteLista = {
  id: string;
  email: string;
  ruolo: "UTENTE" | "AMMINISTRATORE";
  stato: "ATTIVO" | "SOSPESO";
  registrato_il: string;
};

const RUOLO = { UTENTE: "Utente", AMMINISTRATORE: "Amministratore" };
const DATA = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome",
  dateStyle: "short",
  timeStyle: "short",
});

const cursoreEmail = (utente: UtenteLista) => utente.email;

/** Pulsante che la riga mostra dopo un'azione: su di lui va il fuoco, che non deve andare perso. */
function chiaveAzione(utente: UtenteLista): string {
  return `${utente.stato === "ATTIVO" ? "sospendi" : "riattiva"}-${utente.id}`;
}

export function Utenti() {
  const { utente: corrente } = useSessione();
  const richiestaRiservata = useRichiesta();
  const pagine = usePagine<UtenteLista>({
    percorso: "/amministrazione/utenti",
    cursore: cursoreEmail,
  });
  const azione = useInvio();
  const [cerca, setCerca] = useState("");
  const [confermaId, setConfermaId] = useState<string | null>(null);
  const [esito, setEsito] = useState<string | null>(null);
  // Pulsante da mettere a fuoco al prossimo render, cercato per data-fuoco
  const daFocalizzare = useRef<string | null>(null);
  const primoNuovoRef = useRef<HTMLTableRowElement>(null);

  useEffect(() => {
    const chiave = daFocalizzare.current;
    if (chiave === null) return;
    const elemento = document.querySelector<HTMLElement>(`[data-fuoco="${chiave}"]`);
    elemento?.focus();
    // Un pulsante ancora disabilitato rifiuta il fuoco: si riprova al render che lo riabilita
    if (elemento && document.activeElement === elemento) daFocalizzare.current = null;
  });

  useEffect(() => {
    if (pagine.primoNuovo !== null) primoNuovoRef.current?.focus();
  }, [pagine.primoNuovo]);

  function apriConferma(utente: UtenteLista) {
    setEsito(null);
    daFocalizzare.current = "conferma";
    setConfermaId(utente.id);
  }

  function annulla(utente: UtenteLista) {
    daFocalizzare.current = `sospendi-${utente.id}`;
    setConfermaId(null);
  }

  async function cambiaStato(utente: UtenteLista) {
    const operazione = utente.stato === "ATTIVO" ? "sospensione" : "riattivazione";
    setEsito(null);
    await azione.invia(async () => {
      try {
        const aggiornato = await richiestaRiservata<UtenteLista>(
          `/amministrazione/utenti/${utente.id}/${operazione}`,
          { metodo: "POST" },
        );
        pagine.aggiornaElemento(aggiornato);
        setEsito(aggiornato.stato === "SOSPESO" ? "Account sospeso." : "Account riattivato.");
        daFocalizzare.current = chiaveAzione(aggiornato);
      } finally {
        setConfermaId(null);
        // In caso di errore il pulsante è quello di prima
        daFocalizzare.current ??= chiaveAzione(utente);
      }
    });
  }

  return (
    <Sottopagina
      titolo="Utenti"
      sommario="Qui trovi gli account registrati. Puoi sospendere un account, che da quel momento non può più accedere, oppure riattivarlo."
    >
      <form
        className="filtri"
        onSubmit={(evento) => {
          evento.preventDefault();
          setEsito(null);
          pagine.applica({ email: cerca });
        }}
        noValidate
      >
        <CampoTesto
          etichetta="Cerca per email"
          value={cerca}
          onChange={(evento) => setCerca(evento.target.value)}
        />
        <button type="submit" disabled={pagine.fase === "attesa"}>
          Cerca
        </button>
      </form>

      {pagine.fase === "attesa" && <p role="status">Caricamento in corso…</p>}
      {pagine.errore && <Avviso messaggio={pagine.errore.messaggio} onRiprova={pagine.riprova} />}
      {azione.erroreGenerale && <Avviso messaggio={azione.erroreGenerale} />}
      {esito && <p role="status">{esito}</p>}

      {pagine.fase === "pronto" && pagine.elementi.length === 0 && <p>Nessun utente trovato.</p>}
      {pagine.elementi.length > 0 && (
        <div className="tabella-scorrevole">
          <table className="tabella tabella-larga">
            <thead>
              <tr>
                <th scope="col">Email</th>
                <th scope="col">Ruolo</th>
                <th scope="col">Stato</th>
                <th scope="col">Registrato il</th>
                <th scope="col">Azioni</th>
              </tr>
            </thead>
            <tbody>
              {pagine.elementi.map((utente, indice) => {
                const primo = indice === pagine.primoNuovo;
                return (
                  <tr
                    key={utente.id}
                    ref={primo ? primoNuovoRef : undefined}
                    tabIndex={primo ? -1 : undefined}
                  >
                    <th scope="row">{utente.email}</th>
                    <td>{RUOLO[utente.ruolo]}</td>
                    <td>{utente.stato === "ATTIVO" ? "Attivo" : "Sospeso"}</td>
                    <td>{DATA.format(new Date(utente.registrato_il))}</td>
                    <td>
                      <AzioniRiga
                        utente={utente}
                        corrente={corrente}
                        confermaAperta={confermaId === utente.id}
                        inCorso={azione.inCorso}
                        onApri={() => apriConferma(utente)}
                        onAnnulla={() => annulla(utente)}
                        onCambia={() => cambiaStato(utente)}
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {pagine.altri && (
        <button
          type="button"
          className="secondario"
          disabled={pagine.caricandoAltri}
          onClick={() => pagine.caricaAltri()}
        >
          Mostra altri
        </button>
      )}
    </Sottopagina>
  );
}

type AzioniRigaProps = {
  utente: UtenteLista;
  corrente: Utente | null;
  confermaAperta: boolean;
  inCorso: boolean;
  onApri: () => void;
  onAnnulla: () => void;
  onCambia: () => void;
};

/** Niente pulsanti sulla propria riga: un amministratore non può sospendere se stesso. */
function AzioniRiga({
  utente,
  corrente,
  confermaAperta,
  inCorso,
  onApri,
  onAnnulla,
  onCambia,
}: AzioniRigaProps) {
  if (utente.id === corrente?.id) return null;

  if (utente.stato === "SOSPESO") {
    return (
      <button
        type="button"
        className="secondario"
        aria-label={`Riattiva ${utente.email}`}
        data-fuoco={chiaveAzione(utente)}
        disabled={inCorso}
        onClick={onCambia}
      >
        Riattiva
      </button>
    );
  }

  if (!confermaAperta) {
    return (
      <button
        type="button"
        className="secondario"
        aria-label={`Sospendi ${utente.email}`}
        data-fuoco={chiaveAzione(utente)}
        onClick={onApri}
      >
        Sospendi
      </button>
    );
  }

  return (
    <div className="conferma">
      <p>
        {`Sospendere ${utente.email}? Non potrà più accedere e le sue campagne in corso si fermeranno.`}
      </p>
      <div className="azioni">
        <button
          type="button"
          className="pericolo"
          data-fuoco="conferma"
          disabled={inCorso}
          onClick={onCambia}
        >
          Conferma la sospensione
        </button>
        <button type="button" className="secondario" onClick={onAnnulla}>
          Annulla
        </button>
      </div>
    </div>
  );
}
