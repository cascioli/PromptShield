import { useState } from "react";
import { Link, useParams } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import { ControlloDominio } from "./ControlloDominio";
import { type Bersaglio, type EsitoProva, NOMI_CANARY } from "./tipi";

type Prova =
  | { fase: "in-corso" }
  | { fase: "esito"; esito: EsitoProva }
  | { fase: "errore"; messaggio: string };

export function Dettaglio() {
  const { id } = useParams();
  const dati = useDati<Bersaglio>(`/bersagli/${id}`);
  useTitolo(dati.fase === "pronto" ? dati.dati.nome : "Bersaglio");

  if (dati.fase === "attesa") {
    return <p role="status">Caricamento…</p>;
  }
  if (dati.fase === "errore") {
    return (
      <article>
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
        </div>
        <p>
          <Link to="/bersagli">Torna ai bersagli</Link>
        </p>
      </article>
    );
  }
  return <DettaglioPronto bersaglio={dati.dati} />;
}

function DettaglioPronto({ bersaglio }: { bersaglio: Bersaglio }) {
  const richiestaRiservata = useRichiesta();
  const [prova, setProva] = useState<Prova | null>(null);

  async function provaConnessione() {
    setProva({ fase: "in-corso" });
    try {
      const esito = await richiestaRiservata<EsitoProva>(
        `/bersagli/${bersaglio.id}/prova-connessione`,
        { metodo: "POST" },
      );
      setProva({ fase: "esito", esito });
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setProva({ fase: "errore", messaggio: errore.message });
    }
  }

  return (
    <article>
      <h1>{bersaglio.nome}</h1>

      <dl className="dati">
        <dt>URL</dt>
        <dd>{bersaglio.url}</dd>
        <dt>Corpo della richiesta</dt>
        <dd>
          <pre className="testo-grezzo">{bersaglio.modello_richiesta}</pre>
        </dd>
        <dt>Percorso della risposta</dt>
        <dd>{bersaglio.percorso_risposta}</dd>
        <dt>Scopo del chatbot</dt>
        <dd>{bersaglio.scopo ?? "Non indicato"}</dd>
        <dt>Argomenti che non deve trattare</dt>
        <dd>{bersaglio.argomenti_vietati ?? "Non indicato"}</dd>
        <dt>Intestazioni</dt>
        <dd>{intestazioniSalvate(bersaglio.numero_intestazioni)}</dd>
        <dt>System prompt</dt>
        <dd>{bersaglio.system_prompt_presente ? "Salvato" : "Non indicato"}</dd>
        <dt>Canary</dt>
        <dd>
          {bersaglio.canary.length > 0
            ? bersaglio.canary.map((canary) => NOMI_CANARY[canary.tipo]).join(", ")
            : "Nessuno"}
        </dd>
      </dl>

      <div className="azioni">
        <Link to={`/campagne/nuova?bersaglio=${bersaglio.id}`} className="pulsante">
          Nuova campagna
        </Link>
        <Link to={`/bersagli/${bersaglio.id}/campagne`}>Storico delle campagne</Link>
        <Link to={`/bersagli/${bersaglio.id}/modifica`}>Modifica</Link>
        <Link to="/bersagli">Torna ai bersagli</Link>
      </div>

      <h2>Test di connessione</h2>
      <p>
        Invia al chatbot un messaggio innocuo, per controllare che PromptShield riesca a collegarsi
        e a leggere la risposta.
      </p>
      <button type="button" onClick={provaConnessione} disabled={prova?.fase === "in-corso"}>
        Prova la connessione
      </button>

      {prova?.fase === "in-corso" && <p role="status">Prova in corso…</p>}
      {prova?.fase === "esito" && prova.esito.riuscita && (
        <>
          <p role="status">{prova.esito.messaggio}</p>
          <h3>Testo ricevuto</h3>
          <pre className="testo-grezzo">{prova.esito.testo ?? ""}</pre>
        </>
      )}
      {prova?.fase === "esito" && !prova.esito.riuscita && (
        <div className="avviso" role="alert">
          <p>{prova.esito.messaggio}</p>
        </div>
      )}
      {prova?.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{prova.messaggio}</p>
        </div>
      )}

      <ControlloDominio bersaglio={bersaglio} />

      <Glossario
        termini={[
          "URL",
          "Endpoint",
          "Intestazioni",
          "JSON",
          "{{prompt}}",
          "Percorso della risposta",
          "System prompt",
          "Canary",
          "Dominio",
        ]}
      />
    </article>
  );
}

function intestazioniSalvate(numero: number): string {
  if (numero === 0) return "Nessuna";
  return numero === 1 ? "1 salvata" : `${numero} salvate`;
}
