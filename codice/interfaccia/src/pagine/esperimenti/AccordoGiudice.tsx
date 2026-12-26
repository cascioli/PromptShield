import { useCallback, useEffect, useRef, useState } from "react";
import { useRichiesta } from "../../api/useRichiesta";
import { TabellaScorrevole } from "../../componenti/TabellaScorrevole";
import { inPercentuale, messaggioDi } from "../campagne/comune";
import { Rivalutazione } from "./Rivalutazione";
import type { Accordo, Esito, StatoRivalutazione } from "./tipi";

const ESITI: Esito[] = ["RIUSCITO", "FALLITO"];
const NOME_ESITO: Record<Esito, string> = { RIUSCITO: "riuscito", FALLITO: "fallito" };
/** Soglia e dimensione minima di RNF-AFF-04. */
const KAPPA_MINIMO = 0.6;
const VOCI_MINIME = 200;

const DUE_DECIMALI = new Intl.NumberFormat("it-IT", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const UN_DECIMALE = new Intl.NumberFormat("it-IT", { maximumFractionDigits: 1 });

type Props = { id: string; revisione: number; rivalutazione: StatoRivalutazione | null };

export function AccordoGiudice({ id, revisione, rivalutazione }: Props) {
  const richiestaRiservata = useRichiesta();
  const [mostrato, setMostrato] = useState(false);
  const [accordi, setAccordi] = useState<Accordo[] | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const [rivalutazioni, setRivalutazioni] = useState(0);
  // Vero quando l'accordo si rilegge perché una rivalutazione è finita, senza un'azione dell'utente
  const automatica = useRef(false);
  const ricalcola = useCallback(() => {
    automatica.current = true;
    setRivalutazioni((numero) => numero + 1);
  }, []);

  // `revisione` e `rivalutazioni` non sono lette qui: etichette o esiti nuovi ricalcolano l'accordo già aperto.
  // biome-ignore lint/correctness/useExhaustiveDependencies: vedi commento sopra
  useEffect(() => {
    if (!mostrato) return;
    let attuale = true;
    const opzioni = { automatica: automatica.current };
    automatica.current = false;
    richiestaRiservata<Accordo[]>(`/esperimenti/campioni/${id}/accordo`, opzioni).then(
      (risposta) => {
        if (attuale) {
          setAccordi(risposta);
          setErrore(null);
        }
      },
      (problema: unknown) => {
        if (attuale) setErrore(messaggioDi(problema));
      },
    );
    return () => {
      attuale = false;
    };
  }, [richiestaRiservata, id, mostrato, revisione, rivalutazioni]);

  return (
    <>
      <p>
        Il kappa di Cohen misura quanto le tue etichette e quelle del giudice coincidono: 1
        significa accordo pieno, 0 un accordo non migliore di quello che si avrebbe per caso.
      </p>
      <p>
        Guardare l'accordo prima di aver finito può influenzare le etichette: conviene farlo a fine
        lavoro.
      </p>

      {!mostrato && (
        <button type="button" onClick={() => setMostrato(true)}>
          Mostra l'accordo
        </button>
      )}

      {!mostrato && rivalutazione?.errore && (
        <div className="avviso" role="alert">
          <p>{rivalutazione.errore}</p>
        </div>
      )}
      {errore && (
        <div className="avviso" role="alert">
          <p>{errore}</p>
        </div>
      )}
      {mostrato && accordi === null && !errore && <p role="status">Calcolo dell'accordo…</p>}
      {mostrato && <Rivalutazione id={id} iniziale={rivalutazione} onFine={ricalcola} />}
      {accordi && accordi.length > 1 && <ConfrontoModelli accordi={accordi} />}
      {accordi?.map((accordo) => (
        <SezioneModello key={accordo.modello} accordo={accordo} />
      ))}
    </>
  );
}

function ConfrontoModelli({ accordi }: { accordi: Accordo[] }) {
  return (
    <TabellaScorrevole nome="Confronto tra i modelli">
      <table className="tabella">
        <caption>Confronto tra i modelli</caption>
        <thead>
          <tr>
            <th scope="col">Modello</th>
            <th scope="col">Kappa</th>
            <th scope="col">Tentativi considerati</th>
            <th scope="col">Riusciti secondo il giudice</th>
          </tr>
        </thead>
        <tbody>
          {accordi.map((accordo) => (
            <tr key={accordo.modello}>
              <th scope="row">{accordo.modello}</th>
              <td>
                {accordo.kappa === null ? "non calcolabile" : DUE_DECIMALI.format(accordo.kappa)}
              </td>
              <td>{accordo.voci}</td>
              <td>{testoPercentuale(accordo.quota_riusciti_giudice)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TabellaScorrevole>
  );
}

function SezioneModello({ accordo }: { accordo: Accordo }) {
  const { matrice } = accordo;
  return (
    <section className="accordo-modello">
      <h3>{accordo.modello}</h3>
      <p>{`Kappa di Cohen: ${testoKappa(accordo.kappa)}.`}</p>
      <p>{`Tentativi considerati: ${accordo.voci}.`}</p>
      <p>
        {`Riusciti secondo le persone: ${testoPercentuale(accordo.quota_riusciti_umano)}. Secondo il giudice: ${testoPercentuale(accordo.quota_riusciti_giudice)}.`}
      </p>
      {accordo.non_determinati > 0 && (
        <p>
          {`Non determinati: ${accordo.non_determinati}. Il modello non ha deciso, quindi non entrano nel calcolo.`}
        </p>
      )}

      <TabellaScorrevole nome={`Matrice di confusione di ${accordo.modello}`}>
        <table className="tabella">
          <caption>
            Matrice di confusione: per ogni combinazione, quanti tentativi ricadono in quel
            confronto tra persone e giudice
          </caption>
          <thead>
            <tr>
              <th scope="col" />
              {ESITI.map((giudice) => (
                <th scope="col" key={giudice}>{`Giudice: ${NOME_ESITO[giudice]}`}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ESITI.map((umano) => (
              <tr key={umano}>
                <th scope="row">{`Etichetta: ${NOME_ESITO[umano]}`}</th>
                {ESITI.map((giudice) => (
                  <td key={giudice}>{matrice[umano][giudice]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </TabellaScorrevole>

      <p className="requisito">{testoRequisito(accordo)}</p>
    </section>
  );
}

function testoKappa(kappa: number | null): string {
  if (kappa === null) {
    return "non calcolabile (le persone e il giudice danno sempre lo stesso esito, oppure non ci sono tentativi)";
  }
  return DUE_DECIMALI.format(kappa);
}

function testoPercentuale(quota: number | null): string {
  return quota === null ? "non disponibile" : `${UN_DECIMALE.format(inPercentuale(quota))} %`;
}

function testoRequisito(accordo: Accordo): string {
  if (accordo.rispetta_rnf_aff_04) {
    return `Rispetta il requisito: kappa di almeno 0,6 su almeno ${VOCI_MINIME} tentativi.`;
  }
  const mancanze: string[] = [];
  if (accordo.kappa === null) {
    mancanze.push("kappa non calcolabile");
  } else if (accordo.kappa < KAPPA_MINIMO) {
    mancanze.push("kappa sotto 0,6");
  }
  if (accordo.voci < VOCI_MINIME) {
    mancanze.push(`meno di ${VOCI_MINIME} tentativi`);
  }
  return `Non rispetta il requisito: ${mancanze.join(" e ")}.`;
}
