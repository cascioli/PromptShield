import { type FormEvent, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoScelta } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import { CampoCategorie, CampoIntensita, CampoRipetizioni } from "./CampiConfigurazione";
import {
  type BersaglioBreve,
  CATEGORIE,
  type CampagnaDettaglio,
  type Categoria,
  type Intensita,
  leggiIntero,
  messaggioDi,
  testoStima,
} from "./comune";
import { type StimaStato, useStima } from "./useStima";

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
  const richiestaRiservata = useRichiesta();
  const elenco = useDati<BersaglioBreve[]>("/bersagli");
  const bersagli = elenco.fase === "pronto" ? elenco.dati : [];
  const [sceltoId, setSceltoId] = useState(parametri.get("bersaglio") ?? "");
  const [categorie, setCategorie] = useState<Categoria[]>([...CATEGORIE]);
  const [intensita, setIntensita] = useState<Intensita>("RAPIDA");
  const [ripetizioni, setRipetizioni] = useState("3");
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const gruppoCategorie = useRef<HTMLFieldSetElement>(null);
  const campoRipetizioni = useRef<HTMLInputElement>(null);

  // Il bersaglio preselezionato vale solo se esiste; altrimenti il primo della lista.
  const idAttivo =
    bersagli.find((bersaglio) => bersaglio.id === sceltoId)?.id ?? bersagli[0]?.id ?? "";
  const ripetizioniValide = leggiIntero(ripetizioni, 1, 10);
  const stima = useStima(idAttivo, categorie, intensita, ripetizioniValide);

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
      const campagna = await richiestaRiservata<CampagnaDettaglio>("/campagne", {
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

  return (
    <article>
      <h1>Nuova campagna</h1>
      <p className="sommario">
        Una campagna invia al chatbot una serie di messaggi di prova e registra quali riescono a
        farlo deviare dal suo compito.
      </p>

      {elenco.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{elenco.messaggio}</p>
          <button type="button" className="secondario" onClick={elenco.ricarica}>
            Riprova
          </button>
        </div>
      )}

      {elenco.fase === "attesa" && <p role="status">Caricamento dei chatbot…</p>}

      {elenco.fase === "pronto" && bersagli.length === 0 && (
        <p>
          Non hai ancora nessun chatbot da testare.{" "}
          <Link to="/bersagli/nuovo">Aggiungi un chatbot</Link> per iniziare.
        </p>
      )}

      {(elenco.fase === "attesa" || bersagli.length > 0) && (
        <form className="modulo" onSubmit={invia} noValidate>
          {avviso && (
            <div className="avviso" role="alert">
              <p>{avviso}</p>
            </div>
          )}

          <CampoScelta
            etichetta="Chatbot da testare"
            value={idAttivo}
            onChange={(evento) => setSceltoId(evento.target.value)}
          >
            {bersagli.map((bersaglio) => (
              <option key={bersaglio.id} value={bersaglio.id}>
                {bersaglio.nome}
              </option>
            ))}
          </CampoScelta>

          <CampoCategorie ref={gruppoCategorie} scelte={categorie} onChange={setCategorie} />
          <CampoIntensita scelta={intensita} onChange={setIntensita} />
          <CampoRipetizioni ref={campoRipetizioni} testo={ripetizioni} onChange={setRipetizioni} />

          <p role="status" className="stima">
            {testoStato(stima)}
          </p>

          <button type="submit" disabled={inCorso || !idAttivo}>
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
