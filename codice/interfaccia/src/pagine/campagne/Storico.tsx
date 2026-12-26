import { Link, useParams } from "react-router";
import { useDati } from "../../api/useRichiesta";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import {
  type BersaglioBreve,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  ETICHETTA_STATO,
  formatoData,
  haReport,
  inLavorazione,
  type VoceStorico,
} from "./comune";
import { Riesegui } from "./Riesegui";
import { SceltaConfronto } from "./SceltaConfronto";

export function Storico() {
  const { id = "" } = useParams();
  const dati = useDati<{ bersaglio: BersaglioBreve; campagne: VoceStorico[] }>(
    `/campagne?bersaglio=${id}`,
  );
  const titolo =
    dati.fase === "pronto" ? `Storico di ${dati.dati.bersaglio.nome}` : "Storico delle campagne";
  useTitolo(titolo);

  return (
    <article>
      <h1>{titolo}</h1>
      <div className="azioni">
        <Link to={`/campagne/nuova?bersaglio=${id}`} className="pulsante">
          Nuova campagna
        </Link>
        <Link to={`/bersagli/${id}`}>Torna al bersaglio</Link>
      </div>

      {dati.fase === "attesa" && <p role="status">Caricamento…</p>}

      {dati.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{dati.messaggio}</p>
          <button type="button" className="secondario" onClick={dati.ricarica}>
            Riprova
          </button>
        </div>
      )}

      {dati.fase === "pronto" &&
        (dati.dati.campagne.length === 0 ? (
          <p>Non hai ancora avviato campagne su questo bersaglio.</p>
        ) : (
          <ul className="storico" aria-label="Campagne">
            {dati.dati.campagne.map((campagna) => (
              <Voce key={campagna.id} campagna={campagna} />
            ))}
          </ul>
        ))}

      {dati.fase === "pronto" && <SceltaConfronto campagne={dati.dati.campagne} />}

      <Glossario
        termini={[
          "Punteggio",
          "Tentativo",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Intensità",
          "Ripetizioni",
          "Campagna interrotta",
          "Campagna sospesa",
          "Riesegui",
        ]}
      />
    </article>
  );
}

function Voce({ campagna }: { campagna: VoceStorico }) {
  const data = formatoData.format(new Date(campagna.avviata_il));
  return (
    <li>
      <p className="storico-data">
        <Link to={`/campagne/${campagna.id}`}>{data}</Link>
      </p>
      <p>Stato: {ETICHETTA_STATO[campagna.stato]}</p>
      <p>
        Punteggio:{" "}
        {campagna.punteggio === null ? "non disponibile" : `${campagna.punteggio} su 100`}
      </p>
      <p>Categorie: {campagna.categorie.map((c) => ETICHETTA_CATEGORIA[c]).join(", ")}</p>
      <p>Intensità: {ETICHETTA_INTENSITA[campagna.intensita]}</p>
      <p>Ripetizioni: {campagna.ripetizioni}</p>
      <div className="azioni">
        {haReport(campagna.stato) && (
          <Link
            to={`/campagne/${campagna.id}/report`}
            aria-label={`Leggi il report della campagna del ${data}`}
          >
            Leggi il report
          </Link>
        )}
        {!inLavorazione(campagna.stato) && (
          <Riesegui
            idCampagna={campagna.id}
            testo="Riesegui"
            nomeAccessibile={`Riesegui la campagna del ${data}`}
          />
        )}
      </div>
    </li>
  );
}
