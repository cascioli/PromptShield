import { useState } from "react";
import { Link, useParams } from "react-router";
import { useAggiornamento } from "../../api/useAggiornamento";
import { useRichiesta } from "../../api/useRichiesta";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import {
  type CampagnaDettaglio,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  ETICHETTA_STATO,
  formatoData,
  haReport,
  inLavorazione,
  messaggioDi,
} from "./comune";
import { Riesegui } from "./Riesegui";

function inCorso(campagna: CampagnaDettaglio): boolean {
  return inLavorazione(campagna.stato);
}

/** Ogni campagna ha una pagina nuova: dopo la riesecuzione non resta niente della precedente. */
export function Campagna() {
  const { id = "" } = useParams();
  return <PaginaCampagna key={id} id={id} />;
}

function PaginaCampagna({ id }: { id: string }) {
  const richiestaRiservata = useRichiesta();
  const { dati: campagna, avviso } = useAggiornamento<CampagnaDettaglio>(
    `/campagne/${id}`,
    inCorso,
  );
  const [inviandoInterruzione, setInviandoInterruzione] = useState(false);
  const [interruzioneRichiesta, setInterruzioneRichiesta] = useState(false);
  const [avvisoInterruzione, setAvvisoInterruzione] = useState<string | null>(null);

  useTitolo(campagna ? `Campagna su ${campagna.bersaglio.nome}` : "Campagna");

  async function interrompi() {
    setInviandoInterruzione(true);
    setAvvisoInterruzione(null);
    try {
      await richiestaRiservata(`/campagne/${id}/interruzione`, { metodo: "POST" });
      setInterruzioneRichiesta(true);
    } catch (errore) {
      setAvvisoInterruzione(messaggioDi(errore));
    } finally {
      setInviandoInterruzione(false);
    }
  }

  if (!campagna) {
    return (
      <article>
        <h1>Campagna</h1>
        {avviso ? (
          <div className="avviso" role="alert">
            <p>{avviso}</p>
          </div>
        ) : (
          <p role="status">Caricamento della campagna…</p>
        )}
      </article>
    );
  }

  const { avanzamento } = campagna;
  const percentuale =
    avanzamento.totale > 0 ? (avanzamento.completati / avanzamento.totale) * 100 : 0;
  const lavorazione = inLavorazione(campagna.stato);

  return (
    <article>
      <h1>{`Campagna su ${campagna.bersaglio.nome}`}</h1>

      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}

      {campagna.stato === "SOSPESA" && (
        <div className="avviso" role="alert">
          <p>
            <strong>Campagna sospesa</strong>
          </p>
          <p>{campagna.motivo_sospensione}</p>
        </div>
      )}

      <dl className="dati-campagna">
        <dt>Stato</dt>
        <dd>
          <span className="stato-campagna">{ETICHETTA_STATO[campagna.stato]}</span>
        </dd>
        <dt>Avviata il</dt>
        <dd>{formatoData.format(new Date(campagna.avviata_il))}</dd>
        {campagna.terminata_il && (
          <>
            <dt>Terminata il</dt>
            <dd>{formatoData.format(new Date(campagna.terminata_il))}</dd>
          </>
        )}
      </dl>

      <div className="azioni">
        {haReport(campagna.stato) && (
          <Link to={`/campagne/${campagna.id}/report`} className="pulsante">
            Leggi il report
          </Link>
        )}
        {!lavorazione && (
          <Riesegui idCampagna={campagna.id} testo="Riesegui con la stessa configurazione" />
        )}
        <Link to={`/bersagli/${campagna.bersaglio.id}/campagne`}>
          Storico di {campagna.bersaglio.nome}
        </Link>
      </div>

      <h2>Avanzamento</h2>
      <div
        role="progressbar"
        aria-label="Avanzamento della campagna"
        aria-valuemin={0}
        aria-valuemax={avanzamento.totale}
        aria-valuenow={avanzamento.completati}
        className="barra"
      >
        <div className="barra-riempimento" style={{ width: `${percentuale}%` }} />
      </div>
      <p className="avanzamento-testo">
        {`${avanzamento.completati} tentativi completati su ${avanzamento.totale}`}
      </p>
      <p className="avanzamento-testo">{`${avanzamento.riusciti} riusciti`}</p>

      {lavorazione && (
        <div className="interruzione">
          {avvisoInterruzione && (
            <div className="avviso" role="alert">
              <p>{avvisoInterruzione}</p>
            </div>
          )}
          {interruzioneRichiesta && (
            <p role="status">
              Interruzione richiesta: la campagna termina dopo il tentativo in corso.
            </p>
          )}
          <button
            type="button"
            onClick={interrompi}
            disabled={inviandoInterruzione || interruzioneRichiesta}
          >
            Interrompi campagna
          </button>
        </div>
      )}

      <h2>Configurazione</h2>
      <dl className="dati-campagna">
        <dt>Categorie</dt>
        <dd>
          <ul className="elenco-semplice">
            {campagna.categorie.map((categoria) => (
              <li key={categoria}>{ETICHETTA_CATEGORIA[categoria]}</li>
            ))}
          </ul>
        </dd>
        <dt>Intensità</dt>
        <dd>{ETICHETTA_INTENSITA[campagna.intensita]}</dd>
        <dt>Ripetizioni</dt>
        <dd>{campagna.ripetizioni}</dd>
      </dl>

      <h2>Che cosa significano questi termini</h2>
      <Glossario
        termini={[
          "Tentativo",
          "Riusciti",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Intensità",
          "Ripetizioni",
          "Campagna interrotta",
          "Campagna sospesa",
        ]}
      />
    </article>
  );
}
