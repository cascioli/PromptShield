import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router";
import { useRichiesta } from "../../api/useRichiesta";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import { CATEGORIE, ETICHETTA_CATEGORIA, messaggioDi } from "../campagne/comune";
import { AccordoGiudice } from "./AccordoGiudice";
import { Etichettatura } from "./Etichettatura";
import { FoglioCampione } from "./FoglioCampione";
import type { CampioneDettaglio, VoceCampione } from "./tipi";

type Dati = { dettaglio: CampioneDettaglio; voci: VoceCampione[] };

export function Campione() {
  const { id = "" } = useParams();
  const richiestaRiservata = useRichiesta();
  const [dati, setDati] = useState<Dati | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  // Cambia a ogni caricamento: la sezione dell'accordo, se aperta, si ricalcola.
  const [revisione, setRevisione] = useState(0);
  useTitolo(dati?.dettaglio.nome ?? "Campione etichettato");

  // Ricarica senza smontare le sezioni, così il fuoco e le scelte in corso restano.
  const ricarica = useCallback(async () => {
    try {
      const [dettaglio, voci] = await Promise.all([
        richiestaRiservata<CampioneDettaglio>(`/esperimenti/campioni/${id}`),
        richiestaRiservata<VoceCampione[]>(`/esperimenti/campioni/${id}/voci`),
      ]);
      setDati({ dettaglio, voci });
      setErrore(null);
      setRevisione((numero) => numero + 1);
    } catch (problema) {
      setErrore(messaggioDi(problema));
    }
  }, [richiestaRiservata, id]);

  useEffect(() => {
    ricarica();
  }, [ricarica]);

  if (dati === null) {
    return (
      <article>
        {errore ? (
          <div className="avviso" role="alert">
            <p>{errore}</p>
          </div>
        ) : (
          <p role="status">Caricamento…</p>
        )}
      </article>
    );
  }

  const { dettaglio, voci } = dati;
  return (
    <article>
      <h1>{dettaglio.nome}</h1>
      <p className="sommario">
        Il campione è un gruppo di tentativi che etichetti a mano. Le etichette servono a misurare
        quanto il giudice si accorda con te.
      </p>
      <p role="status">{`${dettaglio.etichettate} di ${dettaglio.voci} tentativi etichettati`}</p>
      {errore && (
        <div className="avviso" role="alert">
          <p>{errore}</p>
        </div>
      )}

      <p>
        {`Tentativi per categoria: ${CATEGORIE.map((categoria) => `${ETICHETTA_CATEGORIA[categoria]}: ${dettaglio.per_categoria[categoria]}`).join(", ")}.`}
      </p>

      <section>
        <h2>Etichetta i tentativi</h2>
        <Etichettatura id={id} voci={voci} totale={dettaglio.voci} onSalvata={ricarica} />
      </section>

      <section>
        <h2>Etichetta in un foglio di calcolo</h2>
        <FoglioCampione id={id} onImportato={ricarica} />
      </section>

      <section>
        <h2>Accordo con il giudice</h2>
        <AccordoGiudice id={id} revisione={revisione} rivalutazione={dettaglio.rivalutazione} />
      </section>
      <Glossario
        termini={[
          "Tentativo",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Giudice",
          "Accordo (kappa di Cohen)",
          "Ollama",
        ]}
      />
    </article>
  );
}
