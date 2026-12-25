import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { useTitolo } from "../../componenti/useTitolo";
import type { VoceElenco } from "./tipi";

export function Elenco() {
  useTitolo("Bersagli");
  const dati = useDati<VoceElenco[]>("/bersagli");
  const [eliminati, setEliminati] = useState<string[]>([]);
  const [eliminazione, setEliminazione] = useState<{ testo: string } | null>(null);
  const statoRef = useRef<HTMLParagraphElement>(null);

  // Il fuoco va sul messaggio di esito, così chi usa la tastiera non perde il punto della pagina.
  useEffect(() => {
    if (eliminazione) statoRef.current?.focus();
  }, [eliminazione]);

  function rimuovi(voce: VoceElenco) {
    setEliminati((precedenti) => [...precedenti, voce.id]);
    setEliminazione({ testo: `Bersaglio «${voce.nome}» eliminato.` });
  }

  return (
    <article>
      <h1>Bersagli</h1>
      <p className="sommario">
        Un bersaglio è il chatbot che vuoi controllare. PromptShield gli invia messaggi di prova per
        verificare se si lascia ingannare.
      </p>
      <p>
        <Link to="/bersagli/nuovo" className="pulsante">
          Nuovo bersaglio
        </Link>
      </p>

      {eliminazione && (
        <p role="status" tabIndex={-1} ref={statoRef}>
          {eliminazione.testo}
        </p>
      )}

      {dati.fase === "attesa" && <p role="status">Caricamento…</p>}

      {dati.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
          <button type="button" className="secondario" onClick={dati.ricarica}>
            Riprova
          </button>
        </div>
      )}

      {dati.fase === "pronto" && (
        <ElencoPronto
          voci={dati.dati.filter((voce) => !eliminati.includes(voce.id))}
          onEliminato={rimuovi}
        />
      )}

      <dl className="glossario">
        <dt>Campagna</dt>
        <dd>
          Una prova completa: PromptShield invia al bersaglio una serie di attacchi, secondo le
          impostazioni che scegli, e calcola il punteggio.
        </dd>
        <dt>Punteggio</dt>
        <dd>
          Un numero da 0 a 100 che riassume la prova. Più il numero è alto, meno attacchi sono
          riusciti.
        </dd>
      </dl>
    </article>
  );
}

function ElencoPronto({
  voci,
  onEliminato,
}: {
  voci: VoceElenco[];
  onEliminato: (voce: VoceElenco) => void;
}) {
  if (voci.length === 0) {
    return <p>Non hai ancora nessun bersaglio.</p>;
  }
  return (
    <ul className="bersagli" aria-label="I tuoi bersagli">
      {voci.map((voce) => (
        <VoceBersaglio key={voce.id} voce={voce} onEliminato={onEliminato} />
      ))}
    </ul>
  );
}

function VoceBersaglio({
  voce,
  onEliminato,
}: {
  voce: VoceElenco;
  onEliminato: (voce: VoceElenco) => void;
}) {
  const richiestaRiservata = useRichiesta();
  const [confermaAperta, setConfermaAperta] = useState(false);
  const [inCorso, setInCorso] = useState(false);
  const [errore, setErrore] = useState<string | null>(null);
  const eliminaRef = useRef<HTMLButtonElement>(null);
  const annullaRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (confermaAperta) annullaRef.current?.focus();
  }, [confermaAperta]);

  function annulla() {
    setConfermaAperta(false);
    eliminaRef.current?.focus();
  }

  async function elimina() {
    setErrore(null);
    setInCorso(true);
    try {
      await richiestaRiservata(`/bersagli/${voce.id}`, { metodo: "DELETE" });
      onEliminato(voce);
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      setErrore(problema.message);
      setInCorso(false);
    }
  }

  return (
    <li>
      <p className="bersagli-nome">
        <Link to={`/bersagli/${voce.id}`}>{voce.nome}</Link>
      </p>
      <p className="bersagli-url">{voce.url}</p>
      <p>{ultimaCampagna(voce)}</p>
      <div className="azioni">
        <Link to={`/bersagli/${voce.id}/campagne`} aria-label={`Storico di ${voce.nome}`}>
          Storico
        </Link>
        <Link to={`/bersagli/${voce.id}/modifica`} aria-label={`Modifica ${voce.nome}`}>
          Modifica
        </Link>
        <button
          type="button"
          className="secondario"
          aria-label={`Elimina ${voce.nome}`}
          ref={eliminaRef}
          onClick={() => setConfermaAperta(true)}
        >
          Elimina
        </button>
      </div>

      {confermaAperta && (
        <fieldset className="conferma">
          <legend>Eliminare il bersaglio «{voce.nome}»?</legend>
          <p>Si eliminano anche le sue campagne. Non si può annullare.</p>
          <div className="azioni">
            <button type="button" className="pericolo" onClick={elimina} disabled={inCorso}>
              Elimina definitivamente
            </button>
            <button type="button" className="secondario" onClick={annulla} ref={annullaRef}>
              Annulla
            </button>
          </div>
        </fieldset>
      )}
      {errore && (
        <p role="alert" className="campo-errore">
          {errore}
        </p>
      )}
    </li>
  );
}

function ultimaCampagna(voce: VoceElenco): string {
  const campagna = voce.ultima_campagna;
  if (campagna === null) {
    return "Nessuna campagna eseguita";
  }
  const data = new Date(campagna.data).toLocaleDateString("it-IT");
  if (campagna.punteggio === null) {
    return `Ultima campagna: ${data}, punteggio non disponibile`;
  }
  return `Ultima campagna: ${data}, punteggio ${campagna.punteggio} su 100`;
}
