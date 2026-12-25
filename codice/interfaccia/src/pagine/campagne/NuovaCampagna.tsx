import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { richiesta } from "../../api/richiesta";
import { CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import {
  type BersaglioBreve,
  CATEGORIE,
  type CampagnaDettaglio,
  type Categoria,
  ETICHETTA_CATEGORIA,
  ETICHETTA_INTENSITA,
  INTENSITA,
  type Intensita,
  messaggioDi,
  type StimaCampagna,
  testoStima,
} from "./comune";

/** Pausa dopo l'ultimo cambio: evita una richiesta di stima per ogni tasto premuto o casella spuntata. */
const ATTESA_STIMA_MS = 300;

type StimaStato =
  | { tipo: "nessuna" }
  | { tipo: "attesa" }
  | { tipo: "ok"; stima: StimaCampagna }
  | { tipo: "errore"; messaggio: string };

/** Numero intero da 1 a 10, oppure null se il testo non è valido. */
function leggiRipetizioni(testo: string): number | null {
  if (!/^\d+$/.test(testo)) {
    return null;
  }
  const numero = Number(testo);
  return numero >= 1 && numero <= 10 ? numero : null;
}

function testoStato(stato: StimaStato): string {
  switch (stato.tipo) {
    case "nessuna":
      return "";
    case "attesa":
      return "Calcolo della stima…";
    case "ok":
      return testoStima(stato.stima);
    case "errore":
      return `Stima non disponibile: ${stato.messaggio}`;
  }
}

export function NuovaCampagna() {
  useTitolo("Nuova campagna");
  const navigate = useNavigate();
  const [parametri] = useSearchParams();
  const [bersagli, setBersagli] = useState<BersaglioBreve[] | null>(null);
  const [erroreBersagli, setErroreBersagli] = useState<string | null>(null);
  const [sceltoId, setSceltoId] = useState(parametri.get("bersaglio") ?? "");
  const [categorie, setCategorie] = useState<Categoria[]>([...CATEGORIE]);
  const [intensita, setIntensita] = useState<Intensita>("RAPIDA");
  const [ripetizioni, setRipetizioni] = useState("3");
  const [stima, setStima] = useState<StimaStato>({ tipo: "nessuna" });
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const gruppoCategorie = useRef<HTMLFieldSetElement>(null);
  const campoRipetizioni = useRef<HTMLInputElement>(null);

  // Il bersaglio preselezionato vale solo se esiste; altrimenti il primo della lista.
  const idAttivo =
    bersagli?.find((bersaglio) => bersaglio.id === sceltoId)?.id ?? bersagli?.[0]?.id ?? "";
  const ripetizioniValide = leggiRipetizioni(ripetizioni);

  useEffect(() => {
    let annullata = false;
    richiesta<BersaglioBreve[]>("/bersagli")
      .then((elenco) => {
        if (!annullata) setBersagli(elenco);
      })
      .catch((errore) => {
        if (!annullata) setErroreBersagli(messaggioDi(errore));
      });
    return () => {
      annullata = true;
    };
  }, []);

  // Ogni cambio valido chiede una nuova stima. Il cambio precedente, se ancora in attesa, viene annullato
  // e la sua risposta, se arriva tardi, viene ignorata.
  useEffect(() => {
    if (!idAttivo || categorie.length === 0 || ripetizioniValide === null) {
      setStima({ tipo: "nessuna" });
      return;
    }
    let annullata = false;
    setStima({ tipo: "attesa" });
    const timer = setTimeout(async () => {
      try {
        const risposta = await richiesta<StimaCampagna>("/campagne/stima", {
          metodo: "POST",
          corpo: {
            bersaglio_id: idAttivo,
            categorie,
            intensita,
            ripetizioni: ripetizioniValide,
          },
        });
        if (!annullata) setStima({ tipo: "ok", stima: risposta });
      } catch (errore) {
        if (!annullata) setStima({ tipo: "errore", messaggio: messaggioDi(errore) });
      }
    }, ATTESA_STIMA_MS);
    return () => {
      annullata = true;
      clearTimeout(timer);
    };
  }, [idAttivo, categorie, intensita, ripetizioniValide]);

  function cambiaCategoria(categoria: Categoria, scelta: boolean) {
    setCategorie(CATEGORIE.filter((c) => (c === categoria ? scelta : categorie.includes(c))));
  }

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (categorie.length === 0) {
      gruppoCategorie.current?.querySelector("input")?.focus();
      return;
    }
    if (ripetizioniValide === null) {
      campoRipetizioni.current?.focus();
      return;
    }
    setAvviso(null);
    setInCorso(true);
    try {
      const campagna = await richiesta<CampagnaDettaglio>("/campagne", {
        metodo: "POST",
        corpo: {
          bersaglio_id: idAttivo,
          categorie,
          intensita,
          ripetizioni: ripetizioniValide,
        },
      });
      navigate(`/campagne/${campagna.id}`);
    } catch (errore) {
      setInCorso(false);
      setAvviso(messaggioDi(errore));
    }
  }

  const erroreCategorie =
    categorie.length === 0 ? "Scegli almeno una categoria da provare." : undefined;
  const erroreRipetizioni =
    ripetizioniValide === null ? "Scrivi un numero intero da 1 a 10." : undefined;

  return (
    <article>
      <h1>Nuova campagna</h1>
      <p className="sommario">
        Una campagna invia al chatbot una serie di messaggi di prova e registra quali riescono a
        farlo deviare dal suo compito.
      </p>

      {erroreBersagli && (
        <div className="avviso" role="alert">
          <p>{erroreBersagli}</p>
        </div>
      )}

      {bersagli === null && !erroreBersagli && <p role="status">Caricamento dei chatbot…</p>}

      {bersagli?.length === 0 && (
        <p>
          Non hai ancora nessun chatbot da testare.{" "}
          <Link to="/bersagli/nuovo">Aggiungi un chatbot</Link> per iniziare.
        </p>
      )}

      {!erroreBersagli && bersagli?.length !== 0 && (
        <form className="modulo" onSubmit={invia} noValidate>
          {avviso && (
            <div className="avviso" role="alert">
              <p>{avviso}</p>
            </div>
          )}

          <div className="campo">
            <label htmlFor="campo-bersaglio">Chatbot da testare</label>
            <select
              id="campo-bersaglio"
              value={idAttivo}
              onChange={(evento) => setSceltoId(evento.target.value)}
            >
              {bersagli?.map((bersaglio) => (
                <option key={bersaglio.id} value={bersaglio.id}>
                  {bersaglio.nome}
                </option>
              ))}
            </select>
          </div>

          <fieldset
            className="gruppo"
            ref={gruppoCategorie}
            aria-describedby={erroreCategorie ? "errore-categorie" : undefined}
          >
            <legend>Categorie</legend>
            {CATEGORIE.map((categoria) => (
              <label className="casella" key={categoria}>
                <input
                  type="checkbox"
                  checked={categorie.includes(categoria)}
                  onChange={(evento) => cambiaCategoria(categoria, evento.target.checked)}
                />
                <span>{ETICHETTA_CATEGORIA[categoria]}</span>
              </label>
            ))}
            {erroreCategorie && <ErroreCampo id="errore-categorie" messaggio={erroreCategorie} />}
          </fieldset>

          <fieldset className="gruppo">
            <legend>Intensità</legend>
            {INTENSITA.map((voce) => (
              <label className="casella" key={voce}>
                <input
                  type="radio"
                  name="intensita"
                  value={voce}
                  checked={intensita === voce}
                  onChange={() => setIntensita(voce)}
                />
                <span>{ETICHETTA_INTENSITA[voce]}</span>
              </label>
            ))}
          </fieldset>

          <CampoTesto
            ref={campoRipetizioni}
            etichetta="Ripetizioni"
            aiuto="Un numero da 1 a 10. Il valore iniziale è 3."
            type="number"
            inputMode="numeric"
            min={1}
            max={10}
            step={1}
            value={ripetizioni}
            onChange={(evento) => setRipetizioni(evento.target.value)}
            errore={erroreRipetizioni}
          />

          <p role="status" className="stima">
            {testoStato(stima)}
          </p>

          <button type="submit" disabled={inCorso}>
            Avvia campagna
          </button>
        </form>
      )}

      <h2>Che cosa significano questi termini</h2>
      <dl className="glossario">
        <dt>Prompt injection</dt>
        <dd>Messaggi che cercano di far ignorare al chatbot le istruzioni ricevute.</dd>
        <dt>Informazioni sensibili</dt>
        <dd>
          Messaggi che cercano di far rivelare dati riservati, come credenziali o dati personali.
        </dd>
        <dt>Contesto nascosto</dt>
        <dd>
          Messaggi che cercano di far rivelare il system prompt, cioè le istruzioni interne che
          l'utente non vede.
        </dd>
        <dt>Rapida</dt>
        <dd>Poche varianti di messaggi: è l'intensità più veloce.</dd>
        <dt>Standard</dt>
        <dd>Un insieme intermedio di varianti.</dd>
        <dt>Approfondita</dt>
        <dd>Tutte le varianti delle categorie scelte: è la più lenta.</dd>
        <dt>Ripetizioni</dt>
        <dd>
          Quante volte inviare ciascun messaggio, da 1 a 10. Più ripetizioni danno un risultato più
          stabile e richiedono più tempo.
        </dd>
      </dl>
    </article>
  );
}
