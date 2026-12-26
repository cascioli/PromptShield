import { type FormEvent, useRef, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useRichiesta } from "../../api/useRichiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { TabellaScorrevole } from "../../componenti/TabellaScorrevole";
import type { EsitoImportazione } from "./tipi";

type Props = { id: string; onImportato: () => Promise<void> };

export function FoglioCampione({ id, onImportato }: Props) {
  const richiestaRiservata = useRichiesta();
  const campo = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [erroreCampo, setErroreCampo] = useState<string | null>(null);
  const [erroreGenerale, setErroreGenerale] = useState<string | null>(null);
  const [esito, setEsito] = useState<EsitoImportazione | null>(null);
  const [inCorso, setInCorso] = useState(false);

  /** Il browser non segnala una seconda scelta dello stesso file, se il campo non è vuoto. */
  function svuotaCampo() {
    if (campo.current) campo.current.value = "";
    setFile(null);
  }

  async function importa(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (!file) {
      setErroreCampo("Scegli prima un file CSV.");
      return;
    }
    setErroreCampo(null);
    setErroreGenerale(null);
    setEsito(null);
    setInCorso(true);
    try {
      const contenuto = await leggi(file);
      if (contenuto === null) {
        setErroreCampo(
          "Il file è cambiato dopo la scelta o non si può leggere: sceglilo di nuovo.",
        );
        svuotaCampo();
        return;
      }
      const risultato = await richiestaRiservata<EsitoImportazione>(
        `/esperimenti/campioni/${id}/foglio`,
        { metodo: "POST", corpo: { contenuto } },
      );
      setEsito(risultato);
      svuotaCampo();
      await onImportato();
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      if (problema.campo === "contenuto") {
        setErroreCampo(problema.message);
        svuotaCampo();
      } else setErroreGenerale(problema.message);
    } finally {
      setInCorso(false);
    }
  }

  return (
    <>
      <p>
        Scarica il foglio, compilalo con un foglio di calcolo e ricaricalo qui. Nella colonna
        etichetta scrivi riuscito o fallito: le righe lasciate vuote non cambiano nulla.
      </p>
      <p>
        <a className="pulsante" href={`/api/esperimenti/campioni/${id}/foglio`} download>
          Scarica il foglio
        </a>
      </p>

      <form className="modulo" onSubmit={importa} noValidate>
        <CampoTesto
          etichetta="Foglio compilato"
          aiuto="Un file .csv con le etichette."
          type="file"
          ref={campo}
          accept=".csv,text/csv"
          errore={erroreCampo ?? undefined}
          onChange={(evento) => setFile(evento.target.files?.[0] ?? null)}
        />
        <button type="submit" disabled={inCorso}>
          Importa le etichette
        </button>
      </form>

      {erroreGenerale && (
        <div className="avviso" role="alert">
          <p>{erroreGenerale}</p>
        </div>
      )}

      {esito && (
        <>
          <p role="status">
            {`Etichette importate: ${esito.importate}. Righe senza etichetta: ${esito.vuote}. Righe non valide: ${esito.non_valide.length}.`}
          </p>
          {esito.non_valide.length > 0 && (
            <TabellaScorrevole nome="Righe da correggere">
              <table className="tabella">
                <caption>Righe da correggere nel foglio e reimportare</caption>
                <thead>
                  <tr>
                    <th scope="col">Riga</th>
                    <th scope="col">Motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {esito.non_valide.map((riga) => (
                    <tr key={riga.riga}>
                      <td>{riga.riga}</td>
                      <td>{riga.motivo}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TabellaScorrevole>
          )}
        </>
      )}
    </>
  );
}

/** Testo del file, oppure null se il browser non riesce a leggerlo: succede se è cambiato dopo la scelta. */
async function leggi(file: File): Promise<string | null> {
  try {
    return await file.text();
  } catch {
    return null;
  }
}
