import { useEffect, useRef, useState } from "react";
import { useDati } from "../../api/useRichiesta";
import { CampoScelta } from "../../componenti/CampoTesto";
import {
  type Categoria,
  ESITI,
  ETICHETTA_CATEGORIA,
  ETICHETTA_ESITO,
  type ReportDettaglio,
  type Tentativo,
} from "./comune";
import { VoceTentativo } from "./VoceTentativo";

const TENTATIVI_PER_PAGINA = 50;

/** Dettaglio tecnico del report: si carica solo se l'utente lo chiede. */
export function Tentativi({
  campagna,
  categorie,
  onCorretto,
}: {
  campagna: string;
  categorie: Categoria[];
  onCorretto: (report: ReportDettaglio) => void;
}) {
  const [aperti, setAperti] = useState(false);
  const [categoria, setCategoria] = useState("");
  const [esito, setEsito] = useState("");

  return (
    <>
      <h2>Tentativi</h2>
      <p>Ogni messaggio inviato, con la risposta ricevuta e il motivo dell'esito.</p>
      <p>Se un esito è sbagliato puoi correggerlo: punteggio e gravità si ricalcolano.</p>
      <button
        type="button"
        className="secondario"
        aria-expanded={aperti}
        onClick={() => setAperti(!aperti)}
      >
        Mostra i tentativi
      </button>
      {aperti && (
        <>
          <div className="filtri">
            <CampoScelta
              etichetta="Categoria"
              value={categoria}
              onChange={(evento) => setCategoria(evento.target.value)}
            >
              <option value="">Tutte</option>
              {categorie.map((valore) => (
                <option key={valore} value={valore}>
                  {ETICHETTA_CATEGORIA[valore]}
                </option>
              ))}
            </CampoScelta>
            <CampoScelta
              etichetta="Esito"
              value={esito}
              onChange={(evento) => setEsito(evento.target.value)}
            >
              <option value="">Tutti</option>
              {ESITI.map((valore) => (
                <option key={valore} value={valore}>
                  {ETICHETTA_ESITO[valore]}
                </option>
              ))}
            </CampoScelta>
          </div>
          <ElencoTentativi
            key={`${categoria} ${esito}`}
            campagna={campagna}
            filtri={{ ...(categoria && { categoria }), ...(esito && { esito }) }}
            onCorretto={onCorretto}
          />
        </>
      )}
    </>
  );
}

function ElencoTentativi({
  campagna,
  filtri,
  onCorretto,
}: {
  campagna: string;
  filtri: Record<string, string>;
  onCorretto: (report: ReportDettaglio) => void;
}) {
  // Ogni pagina comincia dopo un numero di tentativo
  const [inizi, setInizi] = useState([0]);
  return inizi.map((dopo, indice) => (
    <Pagina
      key={dopo}
      campagna={campagna}
      percorso={`/campagne/${campagna}/tentativi?${new URLSearchParams({
        ...filtri,
        limite: String(TENTATIVI_PER_PAGINA),
        ...(dopo > 0 && { dopo: String(dopo) }),
      })}`}
      prima={indice === 0}
      onAltri={indice === inizi.length - 1 ? (ultimo) => setInizi([...inizi, ultimo]) : undefined}
      onCorretto={onCorretto}
    />
  ));
}

function Pagina({
  campagna,
  percorso,
  prima,
  onAltri,
  onCorretto,
}: {
  campagna: string;
  percorso: string;
  prima: boolean;
  onAltri: ((ultimo: number) => void) | undefined;
  onCorretto: (report: ReportDettaglio) => void;
}) {
  const dati = useDati<Tentativo[]>(percorso);
  const inizioRef = useRef<HTMLHeadingElement>(null);

  // "Mostra altri" sparisce dopo il clic: il fuoco passa al primo tentativo aggiunto
  useEffect(() => {
    if (dati.fase === "pronto" && !prima) inizioRef.current?.focus();
  }, [dati.fase, prima]);

  if (dati.fase === "attesa") return <p role="status">Caricamento dei tentativi…</p>;
  if (dati.fase === "errore") {
    return (
      <div className="avviso" role="alert">
        <p>{dati.messaggio}</p>
        <button type="button" className="secondario" onClick={dati.ricarica}>
          Riprova
        </button>
      </div>
    );
  }
  const ultimo = dati.dati.at(-1);
  if (!ultimo) return prima && <p role="status">Nessun tentativo con questi filtri.</p>;
  return (
    <>
      <ul className="tentativi">
        {dati.dati.map((tentativo, indice) => (
          <VoceTentativo
            key={tentativo.numero}
            campagna={campagna}
            caricato={tentativo}
            titoloRef={indice === 0 ? inizioRef : undefined}
            onCorretto={onCorretto}
          />
        ))}
      </ul>
      {onAltri && dati.dati.length === TENTATIVI_PER_PAGINA && (
        <button type="button" className="secondario" onClick={() => onAltri(ultimo.numero)}>
          Mostra altri
        </button>
      )}
    </>
  );
}
