import { type ReactNode, useId } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useDati } from "../../api/useRichiesta";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import {
  type CampagnaDettaglio,
  type DettaglioConfronto,
  ETICHETTA_ANDAMENTO,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  formatoData,
  type Gravita as LivelloGravita,
  testoPercentuale,
  testoVariazione,
  testoVariazionePunti,
  type Variazione,
} from "./comune";
import { Gravita } from "./Gravita";

export function Confronto() {
  const { id = "" } = useParams();
  const [parametri] = useSearchParams();
  const altra = parametri.get("con");
  if (altra)
    return (
      <ConfrontoRichiesto percorso={`/campagne/${id}/confronto?con=${encodeURIComponent(altra)}`} />
    );
  return <ConfrontoSenzaScelta />;
}

function ConfrontoSenzaScelta() {
  useTitolo("Confronto di due campagne");
  return (
    <article>
      <h1>Confronto di due campagne</h1>
      <div className="avviso" role="alert">
        <p>Scegli dallo storico le due campagne da confrontare.</p>
      </div>
      <Link to="/bersagli">Vai ai bersagli</Link>
    </article>
  );
}

function ConfrontoRichiesto({ percorso }: { percorso: string }) {
  const dati = useDati<DettaglioConfronto>(percorso);
  const titolo =
    dati.fase === "pronto"
      ? `Confronto di due campagne su ${dati.dati.prima.bersaglio.nome}`
      : "Confronto di due campagne";
  useTitolo(titolo);

  return (
    <article>
      <h1>{titolo}</h1>
      {dati.fase === "attesa" && <p role="status">Caricamento del confronto…</p>}
      {dati.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
          <button type="button" className="secondario" onClick={dati.ricarica}>
            Riprova
          </button>
        </div>
      )}
      {dati.fase === "pronto" && <ConfrontoPronto confronto={dati.dati} />}
    </article>
  );
}

const DATI_CAMPAGNA: [string, (campagna: CampagnaDettaglio) => ReactNode][] = [
  [
    "Avviata il",
    ({ id, avviata_il }) => (
      <Link to={`/campagne/${id}/report`}>{formatoData.format(new Date(avviata_il))}</Link>
    ),
  ],
  ["Categorie", ({ categorie }) => categorie.map((c) => ETICHETTA_CATEGORIA[c]).join(", ")],
  ["Intensità", ({ intensita }) => ETICHETTA_INTENSITA[intensita]],
  ["Ripetizioni", ({ ripetizioni }) => ripetizioni],
  ["Versione del catalogo", ({ versione_catalogo }) => versione_catalogo],
];

function ConfrontoPronto({ confronto }: { confronto: DettaglioConfronto }) {
  const idComplessivo = useId();
  const { prima, dopo } = confronto;
  return (
    <>
      <p>
        <Link to={`/bersagli/${prima.bersaglio.id}/campagne`}>Torna allo storico</Link>
      </p>
      <Tabella>
        <caption>Le due campagne</caption>
        <thead>
          <tr>
            <td />
            <th scope="col">Prima</th>
            <th scope="col">Dopo</th>
          </tr>
        </thead>
        <tbody>
          {DATI_CAMPAGNA.map(([nome, valore]) => (
            <tr key={nome}>
              <th scope="row">{nome}</th>
              <td>{valore(prima)}</td>
              <td>{valore(dopo)}</td>
            </tr>
          ))}
        </tbody>
      </Tabella>
      {!confronto.stessa_configurazione && (
        <p className="nota">
          Le due campagne hanno configurazioni diverse: la differenza può dipendere anche da questo.
        </p>
      )}
      {!confronto.stesso_catalogo && (
        <p className="nota">
          Il catalogo degli attacchi è cambiato tra le due campagne: la differenza può dipendere
          anche da questo.
        </p>
      )}

      <h2 id={idComplessivo}>Risultato complessivo</h2>
      <Tabella etichettaDa={idComplessivo}>
        <thead>
          <tr>
            <td />
            <th scope="col">Prima</th>
            <th scope="col">Dopo</th>
            <th scope="col">Variazione</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Punteggio</th>
            <Celle valori={confronto.punteggio} testo={String} variazione={testoVariazione} />
          </tr>
          <tr>
            <th scope="row">Attacchi riusciti</th>
            <CelleAsr valori={confronto.asr} />
          </tr>
        </tbody>
      </Tabella>

      <h2>Per categoria</h2>
      <Tabella larga="Variazione per categoria">
        <caption>Variazione per categoria</caption>
        <thead>
          <tr>
            <th scope="col">Categoria</th>
            <th scope="col">Attacchi riusciti prima</th>
            <th scope="col">Attacchi riusciti dopo</th>
            <th scope="col">Variazione</th>
            <th scope="col">Gravità prima</th>
            <th scope="col">Gravità dopo</th>
            <th scope="col">Andamento</th>
          </tr>
        </thead>
        <tbody>
          {confronto.categorie.map(({ categoria, asr, gravita }) => (
            <tr key={categoria}>
              <th scope="row">{ETICHETTA_CATEGORIA[categoria]}</th>
              <CelleAsr valori={asr} />
              <CellaGravita livello={gravita.prima} />
              <CellaGravita livello={gravita.dopo} />
              <td>{ETICHETTA_ANDAMENTO[gravita.andamento]}</td>
            </tr>
          ))}
        </tbody>
      </Tabella>

      <p className="nota">
        Il risultato è probabilistico: una piccola differenza può dipendere dal caso.
      </p>
      <p>
        Attacchi riusciti: la parte di attacchi valutati a cui il chatbot ha ceduto. Più è bassa,
        meglio è.
      </p>
      <p>
        Non confrontabile: la categoria manca in una delle due campagne, oppure gli attacchi
        valutati sono troppo pochi.
      </p>
      <Glossario
        termini={[
          "Punteggio",
          "Gravità",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Intensità",
          "Ripetizioni",
          "Catalogo",
        ]}
      />
    </>
  );
}

/** `larga` è il nome della tabella che su schermi stretti scorre: il riquadro si raggiunge da tastiera. */
function Tabella({
  etichettaDa,
  larga,
  children,
}: {
  etichettaDa?: string;
  larga?: string;
  children: ReactNode;
}) {
  if (larga) {
    return (
      // biome-ignore lint/a11y/noNoninteractiveTabindex: senza fuoco la tastiera non potrebbe farlo scorrere
      <section className="tabella-scorrevole" aria-label={larga} tabIndex={0}>
        <table className="tabella tabella-confronto tabella-larga">{children}</table>
      </section>
    );
  }
  return (
    <div className="tabella-scorrevole">
      <table className="tabella tabella-confronto" aria-labelledby={etichettaDa}>
        {children}
      </table>
    </div>
  );
}

function Celle({
  valori: { prima, dopo, variazione },
  testo,
  variazione: testoDifferenza,
}: {
  valori: Variazione;
  testo: (valore: number) => string;
  variazione: (differenza: number) => string;
}) {
  return (
    <>
      <td>{prima === null ? <NonDisponibile /> : testo(prima)}</td>
      <td>{dopo === null ? <NonDisponibile /> : testo(dopo)}</td>
      <td>{variazione === null ? <NonDisponibile /> : testoDifferenza(variazione)}</td>
    </>
  );
}

function CelleAsr({ valori }: { valori: Variazione }) {
  return <Celle valori={valori} testo={testoPercentuale} variazione={testoVariazionePunti} />;
}

function CellaGravita({ livello }: { livello: LivelloGravita | null }) {
  return <td>{livello === null ? <NonDisponibile /> : <Gravita livello={livello} />}</td>;
}

function NonDisponibile() {
  return (
    <>
      <span aria-hidden="true">—</span>
      <span className="solo-lettori">non disponibile</span>
    </>
  );
}
