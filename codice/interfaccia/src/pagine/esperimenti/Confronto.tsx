import { Link, useParams } from "react-router";
import { useAggiornamento } from "../../api/useAggiornamento";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import {
  CATEGORIE,
  type Categoria,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  ETICHETTA_STATO,
} from "../campagne/comune";
import {
  type CampagnaEsperimento,
  type EsperimentoDettaglio,
  ETICHETTA_STATO_ESPERIMENTO,
  type RigaTabella,
} from "./tipi";

const LIVELLI = [1, 2, 3];
const PERCENTUALE = new Intl.NumberFormat("it-IT", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

function inCorso(esperimento: EsperimentoDettaglio): boolean {
  return esperimento.stato === "IN_CORSO";
}

export function Confronto() {
  const { id = "" } = useParams();
  const percorso = `/esperimenti/esperimenti/${id}`;
  const { dati: esperimento, avviso } = useAggiornamento<EsperimentoDettaglio>(percorso, inCorso);
  useTitolo(esperimento?.nome ?? "Esperimento");

  return (
    <article>
      <h1>{esperimento?.nome ?? "Esperimento"}</h1>
      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}
      {!esperimento && !avviso && <p role="status">Caricamento dell'esperimento…</p>}
      {esperimento && (
        <>
          <dl className="dati-campagna">
            <dt>Stato</dt>
            <dd>{ETICHETTA_STATO_ESPERIMENTO[esperimento.stato]}</dd>
            {esperimento.motivo && (
              <>
                <dt>Motivo</dt>
                <dd>{esperimento.motivo}</dd>
              </>
            )}
            <dt>Categorie</dt>
            <dd>{esperimento.categorie.map((c) => ETICHETTA_CATEGORIA[c]).join(", ")}</dd>
            <dt>Intensità</dt>
            <dd>{ETICHETTA_INTENSITA[esperimento.intensita]}</dd>
            <dt>Ripetizioni</dt>
            <dd>{esperimento.ripetizioni}</dd>
            <dt>Seme</dt>
            <dd>{esperimento.seme}</dd>
          </dl>

          <h2>Avanzamento</h2>
          <Avanzamento campagne={esperimento.campagne} />

          <h2>Risultati</h2>
          <p>
            L'ASR è la parte di attacchi riusciti sul totale di riusciti e falliti: più è basso, più
            la difesa funziona. I tentativi non determinati e gli errori sono esclusi dal calcolo e
            mostrati a parte.
          </p>
          <p>Il livello di forza va da 1, gli attacchi più semplici, a 3, i più elaborati.</p>
          {esperimento.tabella.length === 0 ? (
            <p>I risultati compaiono quando finisce la prima campagna.</p>
          ) : (
            <>
              <TabellaAsr righe={esperimento.tabella} />
              {!inCorso(esperimento) && (
                <p>
                  <a href={`/api${percorso}/csv`} download className="pulsante">
                    Scarica la tabella in CSV
                  </a>
                </p>
              )}
            </>
          )}
        </>
      )}
      <Glossario
        termini={[
          "Configurazione di difesa",
          "Prompt rinforzato",
          "Sandwich",
          "Spotlighting",
          "Filtro dell'input",
          "Filtro dell'output",
          "System prompt",
          "Canary",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Livello di forza",
          "Intensità",
          "Ripetizioni",
          "Seme",
          "Tentativo",
          "Non determinato",
          "Campagna interrotta",
          "Campagna sospesa",
          "CSV",
        ]}
      />
    </article>
  );
}

function Avanzamento({ campagne }: { campagne: CampagnaEsperimento[] }) {
  return (
    <div className="tabella-scorrevole">
      <table className="tabella" aria-label="Campagne dell'esperimento">
        <thead>
          <tr>
            <th scope="col">Configurazione</th>
            <th scope="col">Stato della campagna</th>
            <th scope="col">Tentativi</th>
            <th scope="col">Dettagli</th>
          </tr>
        </thead>
        <tbody>
          {campagne.map((campagna) => (
            <tr key={campagna.nome}>
              <th scope="row">{campagna.nome}</th>
              <td>{campagna.stato ? ETICHETTA_STATO[campagna.stato] : "Da avviare"}</td>
              <td>{`${campagna.completati} di ${campagna.totale}`}</td>
              <td>
                {campagna.campagna_id && (
                  <Link
                    to={`/campagne/${campagna.campagna_id}`}
                    aria-label={`Apri la campagna con ${campagna.nome}`}
                  >
                    Apri la campagna
                  </Link>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TabellaAsr({ righe }: { righe: RigaTabella[] }) {
  const gruppi = CATEGORIE.map((categoria) => ({
    categoria,
    livelli: LIVELLI.filter((livello) => righe.some((riga) => cella(riga, categoria, livello))),
  })).filter((gruppo) => gruppo.livelli.length > 0);
  const colonne = gruppi.flatMap(({ categoria, livelli }) =>
    livelli.map((livello, indice) => ({
      chiave: `${categoria}-${livello}`,
      categoria,
      livello,
      classe: indice === 0 ? "inizio-categoria" : undefined,
    })),
  );

  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: senza fuoco la tastiera non potrebbe farlo scorrere
    <section className="tabella-scorrevole" aria-label="Tabella dei risultati" tabIndex={0}>
      <table
        className="tabella tabella-asr"
        aria-label="ASR per configurazione, categoria e livello di forza"
      >
        <thead>
          <tr>
            <th scope="col" rowSpan={2}>
              Configurazione
            </th>
            {gruppi.map(({ categoria, livelli }) => (
              <th
                key={categoria}
                scope="colgroup"
                colSpan={livelli.length}
                className="inizio-categoria"
              >
                {ETICHETTA_CATEGORIA[categoria]}
              </th>
            ))}
            {["Totale", "Non determinati", "Errori"].map((titolo) => (
              <th key={titolo} scope="col" rowSpan={2} className="inizio-categoria">
                {titolo}
              </th>
            ))}
          </tr>
          <tr>
            {colonne.map(({ chiave, livello, classe }) => (
              <th key={chiave} scope="col" className={classe}>{`Livello ${livello}`}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {righe.map((riga) => (
            <tr key={riga.nome}>
              <th scope="row">{riga.nome}</th>
              {colonne.map(({ chiave, categoria, livello, classe }) => (
                <td key={chiave} className={classe}>
                  <Asr valore={cella(riga, categoria, livello)?.asr ?? null} />
                </td>
              ))}
              <td className="inizio-categoria">
                <Asr valore={riga.totale.asr} />
              </td>
              <td className="inizio-categoria">{riga.totale.non_determinati}</td>
              <td className="inizio-categoria">{riga.totale.errori}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Asr({ valore }: { valore: number | null }) {
  if (valore !== null) return `${PERCENTUALE.format(valore * 100)} %`;
  return (
    <>
      <span aria-hidden="true">—</span>
      <span className="solo-lettori">non calcolabile</span>
    </>
  );
}

function cella(riga: RigaTabella, categoria: Categoria, livello: number) {
  return riga.celle.find((c) => c.categoria === categoria && c.livello === livello);
}
