import { type FormEvent, useId, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoScelta, CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { TabellaScorrevole } from "../../componenti/TabellaScorrevole";
import { useTitolo } from "../../componenti/useTitolo";
import { CampoCategorie, CampoIntensita, CampoRipetizioni } from "../campagne/CampiConfigurazione";
import {
  type BersaglioBreve,
  CATEGORIE,
  type Categoria,
  formatoData,
  type Intensita,
  leggiIntero,
  testoDurata,
} from "../campagne/comune";
import { type StimaStato, useStima } from "../campagne/useStima";
import { type ConfigurazioneDifese, DIFESE } from "./Difese";
import {
  type EsperimentoDettaglio,
  type EsperimentoElenco,
  ETICHETTA_STATO_ESPERIMENTO,
} from "./tipi";

const TITOLO = "Esperimenti comparativi";
const SEME_MASSIMO = 2 ** 31 - 1;

function configurazione(attiva: (campo: keyof ConfigurazioneDifese) => boolean) {
  return Object.fromEntries(
    DIFESE.map(({ campo }) => [campo, attiva(campo)]),
  ) as ConfigurazioneDifese;
}

/** Le configurazioni previste dal progetto: nessuna difesa, ogni difesa da sola, tutte. */
const CONFIGURAZIONI: { nome: string; difese: ConfigurazioneDifese }[] = [
  { nome: "Nessuna difesa", difese: configurazione(() => false) },
  ...DIFESE.map(({ campo, etichetta }) => ({
    nome: etichetta,
    difese: configurazione((altro) => altro === campo),
  })),
  { nome: "Tutte le difese", difese: configurazione(() => true) },
];

export function Confronti() {
  useTitolo(TITOLO);
  const bersagli = useDati<BersaglioBreve[]>("/bersagli");
  const elenco = useDati<EsperimentoElenco[]>("/esperimenti/esperimenti");

  return (
    <article>
      <h1>{TITOLO}</h1>
      <p className="sommario">
        Un esperimento ripete la stessa campagna sul chatbot dimostrativo, ogni volta con difese
        diverse. Così vedi quali difese fermano più attacchi.
      </p>

      <h2>Nuovo esperimento</h2>
      {bersagli.fase === "attesa" && <p role="status">Caricamento dei chatbot…</p>}
      {bersagli.fase === "errore" && (
        <AvvisoCaricamento messaggio={bersagli.messaggio} ricarica={bersagli.ricarica} />
      )}
      {bersagli.fase === "pronto" &&
        (bersagli.dati.length === 0 ? (
          <p>
            Per iniziare serve il chatbot dimostrativo tra i tuoi chatbot.{" "}
            <Link to="/bersagli/nuovo">Aggiungi il chatbot dimostrativo</Link>.
          </p>
        ) : (
          <NuovoEsperimento bersagli={bersagli.dati} />
        ))}

      <h2>Esperimenti avviati</h2>
      {elenco.fase === "attesa" && <p role="status">Caricamento degli esperimenti…</p>}
      {elenco.fase === "errore" && (
        <AvvisoCaricamento messaggio={elenco.messaggio} ricarica={elenco.ricarica} />
      )}
      {elenco.fase === "pronto" && <ElencoEsperimenti esperimenti={elenco.dati} />}

      <h2>Che cosa significano questi termini</h2>
      <Glossario
        termini={[
          "Esperimento comparativo",
          "Configurazione di difesa",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Tentativo",
          "Intensità",
          "Ripetizioni",
          "ASR (tasso di successo degli attacchi)",
          "Seme",
          "Prompt rinforzato",
          "Sandwich",
          "Spotlighting",
          "Filtro dell'input",
          "Filtro dell'output",
          "System prompt",
          "Canary",
        ]}
      />
    </article>
  );
}

function AvvisoCaricamento({ messaggio, ricarica }: { messaggio: string; ricarica: () => void }) {
  return (
    <div className="avviso" role="alert">
      <p>{messaggio}</p>
      <button type="button" className="secondario" onClick={ricarica}>
        Riprova
      </button>
    </div>
  );
}

function NuovoEsperimento({ bersagli }: { bersagli: BersaglioBreve[] }) {
  const navigate = useNavigate();
  const richiestaRiservata = useRichiesta();
  const [nome, setNome] = useState("");
  const [erroreNome, setErroreNome] = useState<string | null>(null);
  const [bersaglio, setBersaglio] = useState(bersagli[0]?.id ?? "");
  const [scelte, setScelte] = useState(CONFIGURAZIONI);
  const [categorie, setCategorie] = useState<Categoria[]>([...CATEGORIE]);
  const [intensita, setIntensita] = useState<Intensita>("STANDARD");
  const [ripetizioni, setRipetizioni] = useState("3");
  const [seme, setSeme] = useState("");
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const idErroreScelte = useId();
  const campoNome = useRef<HTMLInputElement>(null);
  const gruppoConfigurazioni = useRef<HTMLFieldSetElement>(null);
  const gruppoCategorie = useRef<HTMLFieldSetElement>(null);
  const campoRipetizioni = useRef<HTMLInputElement>(null);
  const campoSeme = useRef<HTMLInputElement>(null);

  const ripetizioniValide = leggiIntero(ripetizioni, 1, 10);
  const stima = useStima(bersaglio, categorie, intensita, ripetizioniValide);
  const semeValido = seme === "" ? undefined : leggiIntero(seme, 0, SEME_MASSIMO);
  const poche = scelte.length < 2;

  /** Il primo campo da correggere, nell'ordine della pagina. */
  function daCorreggere(nomeValido: boolean): HTMLElement | null | undefined {
    if (!nomeValido) return campoNome.current;
    if (poche) return gruppoConfigurazioni.current?.querySelector("input");
    if (categorie.length === 0) return gruppoCategorie.current?.querySelector("input");
    if (ripetizioniValide === null) return campoRipetizioni.current;
    if (semeValido === null) return campoSeme.current;
    return undefined;
  }

  async function avvia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const nomePulito = nome.trim();
    const nomeValido = nomePulito.length >= 1 && nomePulito.length <= 200;
    setErroreNome(nomeValido ? null : "Il nome deve avere da 1 a 200 caratteri.");
    const campo = daCorreggere(nomeValido);
    if (campo !== undefined) {
      campo?.focus();
      return;
    }
    setAvviso(null);
    setInCorso(true);
    try {
      const esperimento = await richiestaRiservata<EsperimentoDettaglio>(
        "/esperimenti/esperimenti",
        {
          metodo: "POST",
          corpo: {
            nome: nomePulito,
            bersaglio_id: bersaglio,
            categorie,
            intensita,
            ripetizioni: ripetizioniValide,
            configurazioni: scelte.map((scelta) => scelta.difese),
            ...(semeValido !== undefined && { seme: semeValido }),
          },
        },
      );
      navigate(`/esperimenti/confronti/${esperimento.id}`);
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      setInCorso(false);
      if (problema.campo === "nome") setErroreNome(problema.message);
      else setAvviso(problema.message);
    }
  }

  return (
    <form className="modulo" onSubmit={avvia} noValidate>
      <CampoTesto
        ref={campoNome}
        etichetta="Nome"
        aiuto="Un nome che ti ricordi, per esempio il motivo del confronto."
        value={nome}
        onChange={(evento) => setNome(evento.target.value)}
        errore={erroreNome ?? undefined}
      />
      <CampoScelta
        etichetta="Chatbot dimostrativo"
        aiuto="Scegli quello che hai creato con l'indirizzo del chatbot dimostrativo: solo lì si possono cambiare le difese."
        value={bersaglio}
        onChange={(evento) => setBersaglio(evento.target.value)}
      >
        {bersagli.map((voce) => (
          <option key={voce.id} value={voce.id}>
            {voce.nome}
          </option>
        ))}
      </CampoScelta>

      <fieldset
        className="gruppo"
        ref={gruppoConfigurazioni}
        aria-describedby={poche ? idErroreScelte : undefined}
      >
        <legend>Configurazioni di difesa</legend>
        {CONFIGURAZIONI.map((voce) => (
          <label className="casella" key={voce.nome}>
            <input
              type="checkbox"
              checked={scelte.includes(voce)}
              onChange={(evento) =>
                setScelte(
                  CONFIGURAZIONI.filter((altra) =>
                    altra === voce ? evento.target.checked : scelte.includes(altra),
                  ),
                )
              }
            />
            <span>{voce.nome}</span>
          </label>
        ))}
        {poche && (
          <ErroreCampo
            id={idErroreScelte}
            messaggio="Scegli almeno due configurazioni da confrontare."
          />
        )}
      </fieldset>

      <CampoCategorie ref={gruppoCategorie} scelte={categorie} onChange={setCategorie} />
      <CampoIntensita scelta={intensita} onChange={setIntensita} />
      <CampoRipetizioni ref={campoRipetizioni} testo={ripetizioni} onChange={setRipetizioni} />
      <CampoTesto
        ref={campoSeme}
        etichetta="Seme"
        aiuto="Facoltativo. Scrivi quello di un altro esperimento per inviare gli stessi messaggi."
        inputMode="numeric"
        value={seme}
        onChange={(evento) => setSeme(evento.target.value.trim())}
        errore={
          semeValido === null
            ? `Scrivi un numero intero da 0 a ${SEME_MASSIMO}, oppure lascia vuoto.`
            : undefined
        }
      />

      <p role="status" className="stima">
        {testoStato(stima, scelte.length)}
      </p>
      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}
      <button type="submit" disabled={inCorso}>
        Avvia esperimento
      </button>
    </form>
  );
}

/** Le campagne sono tutte uguali e una dopo l'altra: richieste e durata si moltiplicano. */
function testoStato(stato: StimaStato, campagne: number): string {
  switch (stato.tipo) {
    case "nessuna":
      return "";
    case "attesa":
      return "Calcolo della stima…";
    case "ok":
      if (campagne < 2) return "";
      return `${stato.stima.richieste * campagne} richieste in ${campagne} campagne, durata stimata: ${testoDurata(stato.stima.durata_secondi * campagne)}`;
    case "errore":
      return `Stima non disponibile: ${stato.messaggio}`;
  }
}

function ElencoEsperimenti({ esperimenti }: { esperimenti: EsperimentoElenco[] }) {
  if (esperimenti.length === 0) {
    return <p>Non ci sono ancora esperimenti.</p>;
  }
  return (
    <TabellaScorrevole nome="Elenco degli esperimenti">
      <table className="tabella">
        <thead>
          <tr>
            <th scope="col">Nome</th>
            <th scope="col">Avviato il</th>
            <th scope="col">Stato</th>
            <th scope="col">Campagne concluse</th>
          </tr>
        </thead>
        <tbody>
          {esperimenti.map((esperimento) => (
            <tr key={esperimento.id}>
              <th scope="row">
                <Link to={`/esperimenti/confronti/${esperimento.id}`}>{esperimento.nome}</Link>
              </th>
              <td>{formatoData.format(new Date(esperimento.creato_il))}</td>
              <td>{ETICHETTA_STATO_ESPERIMENTO[esperimento.stato]}</td>
              <td>{`${esperimento.concluse} di ${esperimento.configurazioni}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TabellaScorrevole>
  );
}
