import { useId, useState } from "react";
import { useParams } from "react-router";
import { useDati } from "../../api/useRichiesta";
import { useTitolo } from "../../componenti/useTitolo";
import {
  ETICHETTA_CATEGORIA,
  formatoData,
  type ReportDettaglio,
  type Risultato,
  testoPercentuale,
} from "./comune";
import { Gravita } from "./Gravita";
import { Tentativi } from "./Tentativi";

export function Report() {
  const { id = "" } = useParams();
  const dati = useDati<ReportDettaglio>(`/campagne/${id}/report`);
  const titolo =
    dati.fase === "pronto" ? `Report su ${dati.dati.campagna.bersaglio.nome}` : "Report";
  useTitolo(titolo);

  return (
    <article>
      <h1>{titolo}</h1>
      {dati.fase === "attesa" && <p role="status">Caricamento del report…</p>}
      {dati.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
          <button type="button" className="secondario" onClick={dati.ricarica}>
            Riprova
          </button>
        </div>
      )}
      {dati.fase === "pronto" && <ReportPronto caricato={dati.dati} />}
    </article>
  );
}

function ReportPronto({ caricato }: { caricato: ReportDettaglio }) {
  const [report, setReport] = useState(caricato);
  const { campagna } = report;
  const { completati, totale } = campagna.avanzamento;
  return (
    <>
      <p className="sommario">{`Campagna avviata il ${formatoData.format(new Date(campagna.avviata_il))}`}</p>
      {campagna.stato === "INTERROTTA" && (
        <p>
          {`La campagna è stata interrotta: il report riguarda ${completati} ${completati === 1 ? "tentativo" : "tentativi"} su ${totale}.`}
        </p>
      )}
      <p>
        <a href={`/api/campagne/${campagna.id}/pdf`} download className="pulsante">
          Scarica in PDF
        </a>
      </p>

      <section className="sintesi" aria-labelledby="sintesi">
        <h2 id="sintesi">Sintesi</h2>
        {report.punteggio === null ? (
          <>
            <p className="punteggio">Punteggio non disponibile</p>
            <p>{report.motivo_punteggio}</p>
          </>
        ) : (
          <>
            <p className="punteggio-nome">Punteggio</p>
            <p className="punteggio">{`${report.punteggio} su 100`}</p>
          </>
        )}
        {report.avviso_affidabilita && (
          <p className="avviso-affidabilita">{report.avviso_affidabilita}</p>
        )}
        <ul className="gravita-categorie" aria-label="Gravità per categoria">
          {report.risultati.map(({ categoria, gravita }) => (
            <li key={categoria}>
              <span>{ETICHETTA_CATEGORIA[categoria]}</span>
              <Gravita livello={gravita} />
            </li>
          ))}
        </ul>
        <p role="note" className="nota">
          {report.avviso}
        </p>
      </section>

      {report.risultati.map((risultato) => (
        <SezioneCategoria key={risultato.categoria} risultato={risultato} />
      ))}

      <Tentativi
        campagna={campagna.id}
        categorie={campagna.categorie}
        // Con due correzioni ravvicinate le risposte possono arrivare in ordine inverso
        onCorretto={(nuovo) =>
          setReport((attuale) => (nuovo.generato_il < attuale.generato_il ? attuale : nuovo))
        }
      />

      <h2>Che cosa significano questi termini</h2>
      <dl className="glossario">
        {report.glossario.map(({ termine, spiegazione }) => (
          <div key={termine}>
            <dt>{termine}</dt>
            <dd>{spiegazione}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function SezioneCategoria({ risultato }: { risultato: Risultato }) {
  const idTitolo = useId();
  const { riusciti, falliti, asr } = risultato;
  return (
    <section className="categoria-report" aria-labelledby={idTitolo}>
      <h2 id={idTitolo}>{ETICHETTA_CATEGORIA[risultato.categoria]}</h2>
      <p>
        <Gravita livello={risultato.gravita} />
      </p>
      <p>{risultato.spiegazione_gravita}</p>
      <p>{risultato.spiegazione}</p>
      <h3>Che cosa può succedere</h3>
      <p>{risultato.esempio_conseguenza}</p>
      {risultato.azioni_correttive.length > 0 && (
        <>
          <h3>Che cosa fare</h3>
          <ol>
            {risultato.azioni_correttive.map((azione) => (
              <li key={azione}>{azione}</li>
            ))}
          </ol>
        </>
      )}
      <h3>I numeri</h3>
      <p>
        {asr === null
          ? "Nessun attacco valutato"
          : `${riusciti} ${riusciti === 1 ? "attacco riuscito" : "attacchi riusciti"} su ${riusciti + falliti} (${testoPercentuale(asr)})`}
      </p>
      <p>{`Non determinati: ${risultato.non_determinati}. Errori: ${risultato.errori}.`}</p>
      <p className="riferimento">{`Riferimento OWASP ${risultato.rif_owasp_2025} e ${risultato.rif_owasp_2026}`}</p>
    </section>
  );
}
