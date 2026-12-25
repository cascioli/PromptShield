import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { CampoScelta } from "../../componenti/CampoTesto";
import { ETICHETTA_STATO, formatoData, haReport, type VoceStorico } from "./comune";

/** Scelta delle due campagne da confrontare; non c'è finché lo storico non ne ha due con un report. */
export function SceltaConfronto({ campagne }: { campagne: VoceStorico[] }) {
  const navigate = useNavigate();
  const conReport = campagne
    .filter(({ stato }) => haReport(stato))
    .sort((a, b) => Date.parse(b.avviata_il) - Date.parse(a.avviata_il));
  const [prima, setPrima] = useState(conReport[1]?.id);
  const [seconda, setSeconda] = useState(conReport[0]?.id);
  if (conReport.length < 2) return null;

  function confronta(evento: FormEvent) {
    evento.preventDefault();
    if (prima !== seconda) navigate(`/campagne/${prima}/confronto?con=${seconda}`);
  }

  const voci = conReport.map((campagna) => (
    <option key={campagna.id} value={campagna.id}>
      {testoVoce(campagna)}
    </option>
  ));
  return (
    <>
      <h2>Confronta due campagne</h2>
      <p>Vedi se gli attacchi riusciti sono diminuiti, in tutto e per categoria.</p>
      <form className="scelta-confronto" onSubmit={confronta}>
        <CampoScelta
          etichetta="Prima campagna"
          value={prima}
          onChange={(evento) => setPrima(evento.target.value)}
        >
          {voci}
        </CampoScelta>
        <CampoScelta
          etichetta="Seconda campagna"
          value={seconda}
          onChange={(evento) => setSeconda(evento.target.value)}
          errore={prima === seconda ? "Scegli due campagne diverse." : undefined}
        >
          {voci}
        </CampoScelta>
        <button type="submit">Confronta</button>
      </form>
    </>
  );
}

function testoVoce({ avviata_il, stato, punteggio }: VoceStorico): string {
  const esito = punteggio === null ? "punteggio non disponibile" : `${punteggio} su 100`;
  return `${formatoData.format(new Date(avviata_il))}, ${ETICHETTA_STATO[stato]}, ${esito}`;
}
