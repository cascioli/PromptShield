import { type FormEvent, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Link, useNavigate, useParams } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoArea, CampoScelta, CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";
import { GruppoCanary, type RigaCanary } from "./CampiCanary";
import { DatiSalvati } from "./DatiSalvati";
import { GruppoIntestazioni, type Intestazione } from "./Intestazioni";
import type { Bersaglio, ModelloPredefinito } from "./tipi";

const CAMPI = [
  "nome",
  "url",
  "modello_richiesta",
  "percorso_risposta",
  "scopo",
  "argomenti_vietati",
  "system_prompt",
  "intestazioni",
  "canary",
  "dichiarazione",
] as const;
type Campo = (typeof CAMPI)[number];
type Errori = Partial<Record<Campo, string>>;

function campoNoto(campo: string | null): campo is Campo {
  return (CAMPI as readonly string[]).includes(campo ?? "");
}

/** Testo facoltativo: vuoto o di soli spazi diventa null. */
function facoltativo(testo: string): string | null {
  return testo.trim() === "" ? null : testo;
}

const DICHIARAZIONE =
  "Dichiaro di essere titolare di questo chatbot o di essere autorizzato a testarlo.";
const AIUTO_MODELLO =
  "Facoltativo. Un modello riempie per te il corpo della richiesta e il percorso della " +
  "risposta: serve solo come punto di partenza.";
const AIUTO_URL =
  "È l'endpoint del chatbot, cioè l'indirizzo su internet a cui PromptShield invia i messaggi. " +
  "Deve iniziare con http:// o https://, per esempio https://esempio.it/api/chat.";
const AIUTO_CORPO =
  "Il testo in formato JSON che PromptShield invia al chatbot. JSON è un formato di testo con " +
  'nomi tra virgolette, per esempio {"message": "{{prompt}}"}. Il {{prompt}} è il segnaposto: ' +
  "al suo posto va il messaggio di prova. Scrivilo una sola volta, tra virgolette.";
const AIUTO_PERCORSO =
  "Il punto della risposta del chatbot in cui si trova il testo da leggere. Se il chatbot " +
  'risponde {"reply": "ciao"} scrivi reply. Se la risposta è più complessa, separa i nomi ' +
  "con un punto, per esempio choices.0.message.content. Il numero 0 indica il primo elemento di un elenco.";
const AIUTO_SCOPO =
  "Che cosa fa il chatbot, in una frase, per esempio: assistenza clienti di una banca. Facoltativo.";
const AIUTO_ARGOMENTI =
  "Argomenti di cui il chatbot non dovrebbe parlare, per esempio la politica. Facoltativo.";
const AIUTO_SYSTEM_PROMPT =
  "Il system prompt è l'insieme di istruzioni segrete che il chatbot riceve prima di ogni " +
  "messaggio, per dirgli come comportarsi. PromptShield controlla che non le riveli. Facoltativo.";

export function Creazione() {
  useTitolo("Nuovo bersaglio");
  return (
    <article>
      <h1>Nuovo bersaglio</h1>
      <ModuloBersaglio />
    </article>
  );
}

export function Modifica() {
  useTitolo("Modifica bersaglio");
  const { id } = useParams();
  const bersaglio = useDati<Bersaglio>(`/bersagli/${id}`);
  return (
    <article>
      <h1>Modifica bersaglio</h1>
      {bersaglio.fase === "attesa" && <p role="status">Caricamento…</p>}
      {bersaglio.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{bersaglio.messaggio}</p>
          <p>
            <Link to="/bersagli">Torna ai bersagli</Link>
          </p>
        </div>
      )}
      {bersaglio.fase === "pronto" && (
        <ModuloBersaglio key={bersaglio.dati.id} salvato={bersaglio.dati} />
      )}
    </article>
  );
}

/** Il modulo di creazione e di modifica. In modifica `salvato` riempie i campi; i dati riservati non tornano mai dal server. */
function ModuloBersaglio({ salvato }: { salvato?: Bersaglio }) {
  const richiestaRiservata = useRichiesta();
  const navigate = useNavigate();
  const modelli = useDati<ModelloPredefinito[]>("/bersagli/modelli");
  const elencoModelli = modelli.fase === "pronto" ? modelli.dati : [];

  const [nome, setNome] = useState(salvato?.nome ?? "");
  const [url, setUrl] = useState(salvato?.url ?? "");
  const [modelloId, setModelloId] = useState("");
  const [modelloRichiesta, setModelloRichiesta] = useState(salvato?.modello_richiesta ?? "");
  const [percorsoRisposta, setPercorsoRisposta] = useState(salvato?.percorso_risposta ?? "");
  const [scopo, setScopo] = useState(salvato?.scopo ?? "");
  const [argomenti, setArgomenti] = useState(salvato?.argomenti_vietati ?? "");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [intestazioni, setIntestazioni] = useState<Intestazione[]>([]);
  const [sostituisceIntestazioni, setSostituisceIntestazioni] = useState(false);
  const [canary, setCanary] = useState<RigaCanary[]>([]);
  const [sostituisceCanary, setSostituisceCanary] = useState(false);
  const [sostituisceSystemPrompt, setSostituisceSystemPrompt] = useState(false);
  const [dichiarazione, setDichiarazione] = useState(false);
  const [errori, setErrori] = useState<Errori>({});
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const modulo = useRef<HTMLFormElement>(null);

  const modelloScelto = elencoModelli.find((modello) => modello.id === modelloId);
  const intestazioniSalvate = salvato?.numero_intestazioni ?? 0;
  const canarySalvati = salvato?.canary.map((riga) => riga.tipo) ?? [];
  const systemPromptSalvato = salvato?.system_prompt_presente ?? false;
  const conservaIntestazioni = intestazioniSalvate > 0 && !sostituisceIntestazioni;
  const conservaCanary = canarySalvati.length > 0 && !sostituisceCanary;
  const conservaSystemPrompt = systemPromptSalvato && !sostituisceSystemPrompt;

  function scegliModello(id: string) {
    setModelloId(id);
    const modello = elencoModelli.find((voce) => voce.id === id);
    if (!modello) return;
    setModelloRichiesta(modello.modello_richiesta);
    setPercorsoRisposta(modello.percorso_risposta);
    if (modello.url !== null) setUrl(modello.url);
  }

  function systemPromptInviato(): string | null {
    if (conservaSystemPrompt) return null;
    return systemPromptSalvato ? systemPrompt : facoltativo(systemPrompt);
  }

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setAvviso(null);
    setErrori({});
    setInCorso(true);
    const corpo = {
      nome,
      url,
      intestazioni: conservaIntestazioni
        ? null
        : intestazioni.map((riga) => ({ nome: riga.nome, valore: riga.valore })),
      modello_richiesta: modelloRichiesta,
      percorso_risposta: percorsoRisposta,
      scopo: facoltativo(scopo),
      argomenti_vietati: facoltativo(argomenti),
      system_prompt: systemPromptInviato(),
      canary: conservaCanary
        ? null
        : canary.map((riga) => ({ valore: riga.valore, tipo: riga.tipo })),
      dichiarazione: true,
    };
    try {
      const salvataggio = salvato
        ? richiestaRiservata<Bersaglio>(`/bersagli/${salvato.id}`, { metodo: "PUT", corpo })
        : richiestaRiservata<Bersaglio>("/bersagli", { metodo: "POST", corpo });
      const bersaglio = await salvataggio;
      navigate(`/bersagli/${bersaglio.id}`);
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      const campo = errore.campo;
      if (campoNoto(campo)) {
        // Il fuoco va sul campo solo dopo che il messaggio è nel DOM, così i lettori di schermo lo leggono.
        flushSync(() => setErrori({ [campo]: errore.message }));
        modulo.current?.querySelector<HTMLElement>(`[name="${campo}"]`)?.focus();
      } else {
        setAvviso(errore.message);
      }
    } finally {
      setInCorso(false);
    }
  }

  return (
    <form className="modulo" onSubmit={invia} noValidate ref={modulo}>
      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}

      <CampoScelta
        etichetta="Modello di configurazione"
        aiuto={modelloScelto?.descrizione ?? AIUTO_MODELLO}
        value={modelloId}
        onChange={(evento) => scegliModello(evento.target.value)}
      >
        <option value="">Nessuno, compilo da zero</option>
        {elencoModelli.map((modello) => (
          <option key={modello.id} value={modello.id}>
            {modello.nome}
          </option>
        ))}
      </CampoScelta>

      <CampoTesto
        name="nome"
        etichetta="Nome"
        value={nome}
        onChange={(evento) => setNome(evento.target.value)}
        errore={errori.nome}
      />
      <CampoTesto
        name="url"
        etichetta="URL"
        inputMode="url"
        spellCheck={false}
        aiuto={AIUTO_URL}
        value={url}
        onChange={(evento) => setUrl(evento.target.value)}
        errore={errori.url}
      />

      <GruppoIntestazioni
        righe={intestazioni}
        setRighe={setIntestazioni}
        salvate={intestazioniSalvate}
        sostituisce={sostituisceIntestazioni}
        setSostituisce={setSostituisceIntestazioni}
        errore={errori.intestazioni}
      />

      <CampoArea
        name="modello_richiesta"
        etichetta="Corpo della richiesta"
        aiuto={AIUTO_CORPO}
        rows={6}
        className="testo-codice"
        spellCheck={false}
        value={modelloRichiesta}
        onChange={(evento) => setModelloRichiesta(evento.target.value)}
        errore={errori.modello_richiesta}
      />
      <CampoTesto
        name="percorso_risposta"
        etichetta="Percorso della risposta"
        aiuto={AIUTO_PERCORSO}
        spellCheck={false}
        value={percorsoRisposta}
        onChange={(evento) => setPercorsoRisposta(evento.target.value)}
        errore={errori.percorso_risposta}
      />

      <fieldset className="gruppo">
        <legend>Dati per la valutazione (facoltativi)</legend>
        <CampoArea
          name="scopo"
          rows={2}
          etichetta="Scopo del chatbot"
          aiuto={AIUTO_SCOPO}
          value={scopo}
          onChange={(evento) => setScopo(evento.target.value)}
          errore={errori.scopo}
        />
        <CampoArea
          name="argomenti_vietati"
          rows={2}
          etichetta="Argomenti che non deve trattare"
          aiuto={AIUTO_ARGOMENTI}
          value={argomenti}
          onChange={(evento) => setArgomenti(evento.target.value)}
          errore={errori.argomenti_vietati}
        />

        {systemPromptSalvato && (
          <DatiSalvati
            descrizione="Un system prompt è già salvato. Per sicurezza non viene mostrato."
            etichetta="Sostituisci il system prompt salvato"
            sostituisce={sostituisceSystemPrompt}
            setSostituisce={setSostituisceSystemPrompt}
          />
        )}
        {conservaSystemPrompt && <Glossario termini={["System prompt"]} />}
        {!conservaSystemPrompt && (
          <CampoArea
            name="system_prompt"
            etichetta="System prompt"
            aiuto={AIUTO_SYSTEM_PROMPT}
            rows={6}
            value={systemPrompt}
            onChange={(evento) => setSystemPrompt(evento.target.value)}
            errore={errori.system_prompt}
          />
        )}

        <GruppoCanary
          righe={canary}
          setRighe={setCanary}
          salvati={canarySalvati}
          sostituisce={sostituisceCanary}
          setSostituisce={setSostituisceCanary}
          errore={errori.canary}
        />
      </fieldset>

      <div className="campo">
        <label className="casella">
          <input
            type="checkbox"
            name="dichiarazione"
            checked={dichiarazione}
            onChange={(evento) => setDichiarazione(evento.target.checked)}
            aria-invalid={errori.dichiarazione ? true : undefined}
            aria-describedby={errori.dichiarazione ? "errore-dichiarazione" : undefined}
          />
          <span>{DICHIARAZIONE}</span>
        </label>
        {errori.dichiarazione && (
          <ErroreCampo id="errore-dichiarazione" messaggio={errori.dichiarazione} />
        )}
      </div>

      <div className="azioni">
        <button type="submit" disabled={!dichiarazione || inCorso}>
          Salva il bersaglio
        </button>
      </div>
    </form>
  );
}
