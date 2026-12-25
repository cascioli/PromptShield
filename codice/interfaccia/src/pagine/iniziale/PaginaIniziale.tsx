import { useCallback, useEffect, useState } from "react";
import { ErroreApi, richiesta } from "../../api/richiesta";

type StatoServizi = {
  base_dati: { risponde: boolean };
  ollama: { risponde: boolean; modelli_mancanti: string[] };
};

type Vista =
  | { fase: "attesa" }
  | { fase: "pronta"; stato: StatoServizi }
  | { fase: "errore"; messaggio: string };

export function PaginaIniziale() {
  const [vista, setVista] = useState<Vista>({ fase: "attesa" });

  const controlla = useCallback(async () => {
    setVista({ fase: "attesa" });
    try {
      setVista({ fase: "pronta", stato: await richiesta<StatoServizi>("/stato") });
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setVista({ fase: "errore", messaggio: errore.message });
    }
  }, []);

  useEffect(() => {
    controlla();
  }, [controlla]);

  return (
    <>
      <h1>PromptShield</h1>
      <p className="sommario">
        Controlla se il tuo chatbot può essere manipolato o indotto a rivelare dati riservati.
      </p>

      {vista.fase === "attesa" && <p role="status">Controllo dei servizi in corso…</p>}

      {vista.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{vista.messaggio}</p>
          <button type="button" onClick={controlla}>
            Riprova
          </button>
        </div>
      )}

      {vista.fase === "pronta" && (
        <section aria-labelledby="titolo-stato">
          <h2 id="titolo-stato">Stato dei servizi</h2>
          <ul className="servizi">
            <li>
              <span>Base dati</span>
              <Risposta risponde={vista.stato.base_dati.risponde} />
            </li>
            <li>
              <span>Ollama</span>
              <Risposta risponde={vista.stato.ollama.risponde} />
              {vista.stato.ollama.modelli_mancanti.length > 0 && (
                <p>
                  Modelli da scaricare: {vista.stato.ollama.modelli_mancanti.join(", ")}. Al primo
                  avvio il download può richiedere alcuni minuti.
                </p>
              )}
            </li>
          </ul>
          <dl className="glossario">
            <dt>Base dati</dt>
            <dd>L'archivio che conserva account, chatbot da testare e risultati.</dd>
            <dt>Ollama</dt>
            <dd>
              Il programma che esegue i modelli linguistici su questo computer. Così le risposte del
              tuo chatbot non vengono inviate a servizi esterni.
            </dd>
          </dl>
        </section>
      )}
    </>
  );
}

function Risposta({ risponde }: { risponde: boolean }) {
  return (
    <strong className={risponde ? "esito esito-positivo" : "esito esito-negativo"}>
      {risponde ? "Risponde" : "Non risponde"}
    </strong>
  );
}
