import { type FormEvent, useEffect, useState } from "react";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoScelta } from "../../componenti/CampoTesto";
import { messaggioDi } from "../campagne/comune";
import type { CampioneDettaglio, StatoRivalutazione } from "./tipi";

const INTERVALLO_AGGIORNAMENTO_MS = 2000;

type Props = {
  id: string;
  /** Rivalutazione conosciuta all'apertura della pagina: può essere in corso o fallita. */
  iniziale: StatoRivalutazione | null;
  onFine: () => void;
};

/** Fa giudicare il campione a un altro modello e ne segue l'avanzamento (UC-33). */
export function Rivalutazione({ id, iniziale, onFine }: Props) {
  const richiestaRiservata = useRichiesta();
  const modelli = useDati<string[]>("/esperimenti/modelli");
  const [scelto, setScelto] = useState("");
  const [stato, setStato] = useState(iniziale !== null && !riuscita(iniziale) ? iniziale : null);
  const [errore, setErrore] = useState<string | null>(null);
  const [erroreCampo, setErroreCampo] = useState<string | null>(null);
  const [inviando, setInviando] = useState(false);
  const lavorazione = stato !== null && inCorso(stato);

  // Una lettura alla volta, finché la rivalutazione finisce o si ferma
  useEffect(() => {
    if (!lavorazione) return;
    let annullata = false;
    let timer = setTimeout(aggiorna, INTERVALLO_AGGIORNAMENTO_MS);

    async function aggiorna() {
      try {
        const { rivalutazione } = await richiestaRiservata<CampioneDettaglio>(
          `/esperimenti/campioni/${id}`,
          { automatica: true },
        );
        if (annullata) return;
        setErrore(null);
        if (rivalutazione === null) {
          setStato(null);
          setErrore("La piattaforma è stata riavviata e la rivalutazione si è fermata: ripetila.");
          onFine();
          return;
        }
        setStato(rivalutazione);
        if (inCorso(rivalutazione)) timer = setTimeout(aggiorna, INTERVALLO_AGGIORNAMENTO_MS);
        else onFine();
      } catch (problema) {
        if (annullata) return;
        const messaggio = messaggioDi(problema);
        // Un errore 4xx, per esempio 404, non si risolve aspettando
        if (
          problema instanceof ErroreApi &&
          problema.statoHttp !== null &&
          problema.statoHttp < 500
        ) {
          setErrore(messaggio);
          setStato(null);
          return;
        }
        setErrore(`${messaggio} L'aggiornamento riprende da solo.`);
        timer = setTimeout(aggiorna, INTERVALLO_AGGIORNAMENTO_MS);
      }
    }

    return () => {
      annullata = true;
      clearTimeout(timer);
    };
  }, [richiestaRiservata, id, lavorazione, onFine]);

  async function rivaluta(evento: FormEvent<HTMLFormElement>, modello: string) {
    evento.preventDefault();
    setErrore(null);
    setErroreCampo(null);
    setStato(null);
    setInviando(true);
    try {
      const dettaglio = await richiestaRiservata<CampioneDettaglio>(
        `/esperimenti/campioni/${id}/rivalutazione`,
        { metodo: "POST", corpo: { modello } },
      );
      setStato(dettaglio.rivalutazione);
    } catch (problema) {
      const messaggio = messaggioDi(problema);
      if (problema instanceof ErroreApi && problema.campo === "modello") setErroreCampo(messaggio);
      else setErrore(messaggio);
    } finally {
      setInviando(false);
    }
  }

  const messaggioErrore = errore ?? stato?.errore ?? null;
  const modello = scelto || (modelli.fase === "pronto" ? (modelli.dati[0] ?? "") : "");
  return (
    <>
      <h3>Confronta un altro modello</h3>
      <p>
        Un altro modello può giudicare gli stessi tentativi, così vedi quale si accorda meglio con
        le etichette delle persone. Tentativi e report delle campagne non cambiano.
      </p>
      {modelli.fase === "attesa" && <p role="status">Caricamento dei modelli…</p>}
      {modelli.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{modelli.messaggio}</p>
          <button type="button" className="secondario" onClick={modelli.ricarica}>
            Riprova
          </button>
        </div>
      )}
      {modelli.fase === "pronto" && (
        <form className="modulo" onSubmit={(evento) => rivaluta(evento, modello)} noValidate>
          <CampoScelta
            etichetta="Modello"
            aiuto="I modelli installati in Ollama."
            value={modello}
            onChange={(evento) => setScelto(evento.target.value)}
            errore={erroreCampo ?? undefined}
          >
            {modelli.dati.map((nome) => (
              <option key={nome} value={nome}>
                {nome}
              </option>
            ))}
          </CampoScelta>
          <button type="submit" disabled={inviando || lavorazione || modello === ""}>
            Rivaluta il campione
          </button>
        </form>
      )}
      {stato !== null && lavorazione && <Avanzamento stato={stato} />}
      {stato !== null && !lavorazione && stato.errore === null && (
        <p role="status">Rivalutazione completata.</p>
      )}
      {messaggioErrore && (
        <div className="avviso" role="alert">
          <p>{messaggioErrore}</p>
        </div>
      )}
    </>
  );
}

function Avanzamento({ stato }: { stato: StatoRivalutazione }) {
  return (
    <>
      <div
        role="progressbar"
        aria-label="Avanzamento della rivalutazione"
        aria-valuemin={0}
        aria-valuemax={stato.totale}
        aria-valuenow={stato.completate}
        className="barra"
      >
        <div
          className="barra-riempimento"
          style={{ width: `${(stato.completate / stato.totale) * 100}%` }}
        />
      </div>
      <p className="avanzamento-testo">
        {`Rivalutati ${stato.completate} tentativi su ${stato.totale} con ${stato.modello}.`}
      </p>
    </>
  );
}

function riuscita(stato: StatoRivalutazione): boolean {
  return stato.errore === null && stato.completate === stato.totale;
}

function inCorso(stato: StatoRivalutazione): boolean {
  return stato.errore === null && stato.completate < stato.totale;
}
