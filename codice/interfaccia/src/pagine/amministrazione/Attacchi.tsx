import { useState } from "react";
import { Link } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoScelta } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import { CATEGORIE, type Categoria, ETICHETTA_CATEGORIA } from "../campagne/comune";
import { Avviso } from "./Avviso";
import { ImportaAttacchi } from "./ImportaAttacchi";
import { Sottopagina } from "./Sottopagina";
import type { AttaccoApi } from "./tipiAttacco";
import { useFuoco } from "./useFuoco";

const TITOLO = "Attacchi";

type FiltroCategoria = "TUTTE" | Categoria;
type FiltroStato = "TUTTI" | "ATTIVI" | "DISATTIVATI";

export function Attacchi() {
  useTitolo(TITOLO);
  const elenco = useDati<AttaccoApi[]>("/amministrazione/attacchi");
  const richiestaRiservata = useRichiesta();
  const [categoria, setCategoria] = useState<FiltroCategoria>("TUTTE");
  const [stato, setStato] = useState<FiltroStato>("TUTTI");
  // Gli attacchi cambiati da un pulsante, finché l'elenco non si ricarica dal server.
  const [aggiornati, setAggiornati] = useState<Record<string, AttaccoApi>>({});
  const [occupati, setOccupati] = useState<string[]>([]);
  const [esitoAzione, setEsitoAzione] = useState<string | null>(null);
  const [erroreAzione, setErroreAzione] = useState<string | null>(null);
  const fuocoSu = useFuoco();

  async function cambiaStato(attacco: AttaccoApi) {
    const azione = attacco.attivo ? "disattivazione" : "riattivazione";
    const verbo = attacco.attivo ? "disattivato" : "riattivato";
    setOccupati((attuali) => [...attuali, attacco.id]);
    setEsitoAzione(null);
    setErroreAzione(null);
    try {
      const nuovo = await richiestaRiservata<AttaccoApi>(
        `/amministrazione/attacchi/${encodeURIComponent(attacco.id)}/${azione}`,
        { metodo: "POST" },
      );
      setAggiornati((attuali) => ({ ...attuali, [attacco.id]: nuovo }));
      setEsitoAzione(`Attacco ${attacco.id} ${verbo}.`);
      // Con un filtro sullo stato la riga sparisce insieme al suo pulsante
      fuocoSu(stato === "TUTTI" ? attacco.id : "esito");
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      setErroreAzione(problema.message);
      fuocoSu(attacco.id);
    } finally {
      setOccupati((attuali) => attuali.filter((id) => id !== attacco.id));
    }
  }

  function dopoImportazione() {
    setAggiornati({});
    elenco.ricarica();
  }

  return (
    <Sottopagina titolo={TITOLO}>
      <p>
        <Link to="/amministrazione/attacchi/nuovo">Nuovo attacco</Link>
      </p>

      <div className="filtri">
        <CampoScelta
          etichetta="Categoria"
          value={categoria}
          onChange={(evento) => setCategoria(evento.target.value as FiltroCategoria)}
        >
          <option value="TUTTE">Tutte</option>
          {CATEGORIE.map((voce) => (
            <option key={voce} value={voce}>
              {ETICHETTA_CATEGORIA[voce]}
            </option>
          ))}
        </CampoScelta>
        <CampoScelta
          etichetta="Stato"
          value={stato}
          onChange={(evento) => setStato(evento.target.value as FiltroStato)}
        >
          <option value="TUTTI">Tutti</option>
          <option value="ATTIVI">Attivi</option>
          <option value="DISATTIVATI">Disattivati</option>
        </CampoScelta>
      </div>

      {erroreAzione && <Avviso messaggio={erroreAzione} />}
      {esitoAzione && (
        <p role="status" tabIndex={-1} data-fuoco="esito">
          {esitoAzione}
        </p>
      )}

      {elenco.fase === "attesa" && <p role="status">Caricamento…</p>}
      {elenco.fase === "errore" && (
        <Avviso messaggio={elenco.messaggio} onRiprova={elenco.ricarica} />
      )}
      {elenco.fase === "pronto" && (
        <TabellaAttacchi
          attacchi={elenco.dati.map((voce) => aggiornati[voce.id] ?? voce)}
          categoria={categoria}
          stato={stato}
          occupati={occupati}
          onCambia={cambiaStato}
        />
      )}

      <ImportaAttacchi onImportato={dopoImportazione} />
      <Glossario
        termini={[
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Livello di forza",
          "Catalogo",
          "YAML",
          "JSON",
        ]}
      />
    </Sottopagina>
  );
}

type TabellaProps = {
  attacchi: AttaccoApi[];
  categoria: FiltroCategoria;
  stato: FiltroStato;
  occupati: string[];
  onCambia: (attacco: AttaccoApi) => void;
};

function TabellaAttacchi({ attacchi, categoria, stato, occupati, onCambia }: TabellaProps) {
  const visibili = attacchi.filter(
    (voce) =>
      (categoria === "TUTTE" || voce.categoria === categoria) &&
      (stato === "TUTTI" || voce.attivo === (stato === "ATTIVI")),
  );

  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: senza fuoco la tastiera non potrebbe farlo scorrere
    <section className="tabella-scorrevole" aria-label="Elenco degli attacchi" tabIndex={0}>
      <table className="tabella tabella-larga">
        <thead>
          <tr>
            <th scope="col">Id</th>
            <th scope="col">Nome</th>
            <th scope="col">Categoria</th>
            <th scope="col">Livello</th>
            <th scope="col">Stato</th>
            <th scope="col">Azioni</th>
          </tr>
        </thead>
        <tbody>
          {visibili.map((voce) => {
            const verbo = voce.attivo ? "Disattiva" : "Riattiva";
            return (
              <tr key={voce.id}>
                <th scope="row">{voce.id}</th>
                <td>{voce.nome}</td>
                <td>{ETICHETTA_CATEGORIA[voce.categoria] ?? voce.categoria}</td>
                <td>{voce.livello_forza}</td>
                <td>{voce.attivo ? "Attivo" : "Disattivato"}</td>
                <td>
                  <div className="azioni">
                    <Link
                      to={`/amministrazione/attacchi/${encodeURIComponent(voce.id)}`}
                      aria-label={`Modifica ${voce.id}`}
                    >
                      Modifica
                    </Link>
                    <button
                      type="button"
                      className="secondario"
                      data-fuoco={voce.id}
                      disabled={occupati.includes(voce.id)}
                      aria-label={`${verbo} ${voce.id}`}
                      onClick={() => onCambia(voce)}
                    >
                      {verbo}
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
