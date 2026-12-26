import { type FormEvent, useRef, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useRichiesta } from "../../api/useRichiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { TabellaScorrevole } from "../../componenti/TabellaScorrevole";
import { Avviso } from "./Avviso";
import type { EsitoImportazioneAttacchi } from "./tipiAttacco";

type Props = { onImportato: () => void };

/** Sezione di importazione: resta montata anche quando l'elenco si ricarica, così l'esito resta visibile. */
export function ImportaAttacchi({ onImportato }: Props) {
  const richiestaRiservata = useRichiesta();
  const campo = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [erroreCampo, setErroreCampo] = useState<string | null>(null);
  const [erroreGenerale, setErroreGenerale] = useState<string | null>(null);
  const [esito, setEsito] = useState<EsitoImportazioneAttacchi | null>(null);
  const [inCorso, setInCorso] = useState(false);

  /** Il browser non segnala una seconda scelta dello stesso file, se il campo non è vuoto. */
  function svuotaCampo() {
    if (campo.current) campo.current.value = "";
    setFile(null);
  }

  async function importa(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (!file) {
      setErroreCampo("Scegli prima un file.");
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
      const risultato = await richiestaRiservata<EsitoImportazioneAttacchi>(
        "/amministrazione/attacchi/importazione",
        { metodo: "POST", corpo: { contenuto } },
      );
      setEsito(risultato);
      svuotaCampo();
      onImportato();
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
    <section>
      <h2>Importa da file</h2>
      <p>
        Puoi caricare un file .yaml o .json con più attacchi insieme. Le voci valide entrano tutte
        insieme; per ognuna delle altre vedi il motivo per cui è rimasta fuori.
      </p>
      <form className="modulo" onSubmit={importa} noValidate>
        <CampoTesto
          etichetta="File degli attacchi"
          aiuto="Un file .yaml, .yml o .json."
          type="file"
          ref={campo}
          accept=".yaml,.yml,.json"
          errore={erroreCampo ?? undefined}
          onChange={(evento) => setFile(evento.target.files?.[0] ?? null)}
        />
        <button type="submit" disabled={inCorso}>
          Importa
        </button>
      </form>

      {erroreGenerale && <Avviso messaggio={erroreGenerale} />}

      {esito && (
        <>
          <p role="status">
            {`Attacchi importati: ${esito.importati.length}. Voci non valide: ${esito.non_valide.length}.`}
          </p>
          {esito.non_valide.length > 0 && (
            <TabellaScorrevole nome="Voci da correggere">
              <table className="tabella">
                <caption>Voci da correggere nel file e importare di nuovo</caption>
                <thead>
                  <tr>
                    <th scope="col">Voce</th>
                    <th scope="col">Motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {esito.non_valide.map((voce, indice) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: due voci possono avere id e motivo uguali
                    <tr key={indice}>
                      <td>{voce.voce}</td>
                      <td>{voce.motivo}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TabellaScorrevole>
          )}
        </>
      )}
    </section>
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
