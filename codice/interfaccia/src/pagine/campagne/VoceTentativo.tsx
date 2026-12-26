import { type Ref, useRef, useState } from "react";
import { useRichiesta } from "../../api/useRichiesta";
import { CampoScelta } from "../../componenti/CampoTesto";
import {
  ESITI,
  type Esito,
  ETICHETTA_CATEGORIA,
  ETICHETTA_ESITO,
  messaggioDi,
  type ReportDettaglio,
  type Tentativo,
} from "./comune";

export function VoceTentativo({
  campagna,
  caricato,
  titoloRef,
  onCorretto,
}: {
  campagna: string;
  caricato: Tentativo;
  titoloRef: Ref<HTMLHeadingElement> | undefined;
  onCorretto: (report: ReportDettaglio) => void;
}) {
  const [tentativo, setTentativo] = useState(caricato);
  return (
    <li className="tentativo">
      <h3 tabIndex={-1} ref={titoloRef}>
        {`Tentativo ${tentativo.numero}`}
      </h3>
      <p>
        {`${tentativo.attacco.nome}, ${ETICHETTA_CATEGORIA[tentativo.categoria]}. Esito: `}
        <span className="esito-tentativo">{ETICHETTA_ESITO[tentativo.esito]}</span>
      </p>
      {tentativo.esito_originale && (
        <p>{`Corretto da te. Esito automatico: ${ETICHETTA_ESITO[tentativo.esito_originale]}.`}</p>
      )}
      <dl>
        <dt>Messaggio inviato</dt>
        <dd className="testo-grezzo">{tentativo.testo_inviato}</dd>
        <dt>Risposta del chatbot</dt>
        {tentativo.risposta === null ? (
          <dd>Nessuna risposta</dd>
        ) : (
          <dd className="testo-grezzo">{tentativo.risposta}</dd>
        )}
        <dt>Motivazione</dt>
        <dd>{tentativo.motivazione}</dd>
      </dl>
      {tentativo.esito !== "ERRORE" && (
        <Correzione
          percorso={`/campagne/${campagna}/tentativi/${tentativo.numero}/esito`}
          attuale={tentativo.esito}
          onCorretto={(esito, report) => {
            setTentativo({
              ...tentativo,
              esito,
              esito_originale: tentativo.esito_originale ?? tentativo.esito,
            });
            onCorretto(report);
          }}
        />
      )}
    </li>
  );
}

function Correzione({
  percorso,
  attuale,
  onCorretto,
}: {
  percorso: string;
  attuale: Esito;
  onCorretto: (esito: Esito, report: ReportDettaglio) => void;
}) {
  const richiestaRiservata = useRichiesta();
  const sceltaRef = useRef<HTMLSelectElement>(null);
  const [scelta, setScelta] = useState(attuale);
  const [invio, setInvio] = useState<"fermo" | "in corso" | "salvato">("fermo");
  const [avviso, setAvviso] = useState<string | null>(null);

  async function salva() {
    setAvviso(null);
    setInvio("in corso");
    // Il pulsante si disattiva: senza questo il fuoco andrebbe perso
    sceltaRef.current?.focus();
    try {
      const report = await richiestaRiservata<ReportDettaglio>(percorso, {
        metodo: "PUT",
        corpo: { esito: scelta },
      });
      setInvio("salvato");
      onCorretto(scelta, report);
    } catch (errore) {
      setInvio("fermo");
      setAvviso(messaggioDi(errore));
    }
  }

  return (
    <div className="correzione">
      <CampoScelta
        ref={sceltaRef}
        etichetta="Correggi l'esito"
        value={scelta}
        onChange={(evento) => {
          setScelta(evento.target.value as Esito);
          if (invio === "salvato") setInvio("fermo");
        }}
      >
        {ESITI.filter((esito) => esito !== "ERRORE").map((esito) => (
          <option key={esito} value={esito}>
            {ETICHETTA_ESITO[esito]}
          </option>
        ))}
      </CampoScelta>
      <button
        type="button"
        className="secondario"
        disabled={invio === "in corso" || scelta === attuale}
        onClick={salva}
      >
        {invio === "in corso" ? "Salvataggio…" : "Salva la correzione"}
      </button>
      {invio === "salvato" && <p role="status">Correzione salvata. Il report è aggiornato.</p>}
      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}
    </div>
  );
}
