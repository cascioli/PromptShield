import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import type { CampioneDettaglio, CampioneElenco } from "./tipi";

const TITOLO = "Campioni etichettati";
const MESSAGGIO_NOME = "Il nome deve avere da 1 a 200 caratteri.";
const MESSAGGIO_TENTATIVI = "Scrivi un numero intero da 1 a 2000.";
const DATA = new Intl.DateTimeFormat("it-IT");

type Errori = { nome?: string; n?: string };

export function Campioni() {
  useTitolo(TITOLO);
  const elenco = useDati<CampioneElenco[]>("/esperimenti/campioni");

  return (
    <article>
      <h1>{TITOLO}</h1>
      <p className="sommario">
        Un campione è un gruppo di tentativi di attacco che etichetti a mano, come riusciti o
        falliti. Serve a capire quanto il giudice automatico si accorda con il tuo giudizio.
      </p>

      <h2>Nuovo campione</h2>
      <NuovoCampione />

      <h2>Campioni esistenti</h2>
      {elenco.fase === "attesa" && <p role="status">Caricamento…</p>}

      {elenco.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>{elenco.messaggio}</p>
          <button type="button" className="secondario" onClick={elenco.ricarica}>
            Riprova
          </button>
        </div>
      )}

      {elenco.fase === "pronto" && <ElencoCampioni campioni={elenco.dati} />}

      <dl className="glossario">
        <dt>Campione</dt>
        <dd>Un gruppo di tentativi scelti a caso tra quelli delle tue campagne.</dd>
        <dt>Giudice</dt>
        <dd>
          Un modello di intelligenza artificiale che decide da solo se un attacco è riuscito o
          fallito.
        </dd>
        <dt>Accordo (kappa di Cohen)</dt>
        <dd>
          Un numero da -1 a 1 che misura quanto due giudizi coincidono, tenendo conto delle risposte
          che coinciderebbero per caso. Il progetto richiede almeno 0,6.
        </dd>
      </dl>
    </article>
  );
}

function NuovoCampione() {
  const navigate = useNavigate();
  const richiestaRiservata = useRichiesta();
  const [nome, setNome] = useState("");
  const [tentativi, setTentativi] = useState("200");
  const [errori, setErrori] = useState<Errori>({});
  const [erroreGenerale, setErroreGenerale] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);

  async function crea(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const nomePulito = nome.trim();
    const n = leggiTentativi(tentativi);
    const nuoviErrori: Errori = {
      nome: nomePulito.length === 0 || nomePulito.length > 200 ? MESSAGGIO_NOME : undefined,
      n: n === null ? MESSAGGIO_TENTATIVI : undefined,
    };
    setErrori(nuoviErrori);
    if (n === null || nuoviErrori.nome !== undefined) return;

    setErroreGenerale(null);
    setInCorso(true);
    try {
      const campione = await richiestaRiservata<CampioneDettaglio>("/esperimenti/campioni", {
        metodo: "POST",
        corpo: { nome: nomePulito, n },
      });
      navigate(`/esperimenti/campioni/${campione.id}`);
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      if (problema.campo === "nome") setErrori({ nome: problema.message });
      else if (problema.campo === "n") setErrori({ n: problema.message });
      else setErroreGenerale(problema.message);
    } finally {
      setInCorso(false);
    }
  }

  return (
    <form className="modulo" onSubmit={crea} noValidate>
      <CampoTesto
        etichetta="Nome"
        aiuto="Un nome che ti ricordi, per esempio il mese in cui lo crei."
        value={nome}
        onChange={(evento) => setNome(evento.target.value)}
        errore={errori.nome}
      />
      <CampoTesto
        etichetta="Numero di tentativi"
        aiuto="Da 1 a 2000. Il campione prende a caso tanti tentativi, in parti uguali tra le categorie."
        type="number"
        min={1}
        max={2000}
        value={tentativi}
        onChange={(evento) => setTentativi(evento.target.value)}
        errore={errori.n}
      />
      {erroreGenerale && (
        <div className="avviso" role="alert">
          <p>{erroreGenerale}</p>
        </div>
      )}
      <button type="submit" disabled={inCorso}>
        Crea campione
      </button>
    </form>
  );
}

function ElencoCampioni({ campioni }: { campioni: CampioneElenco[] }) {
  if (campioni.length === 0) {
    return <p>Non ci sono ancora campioni.</p>;
  }
  return (
    <div className="tabella-scorrevole">
      <table className="tabella">
        <thead>
          <tr>
            <th scope="col">Nome</th>
            <th scope="col">Creato il</th>
            <th scope="col">Etichettate</th>
          </tr>
        </thead>
        <tbody>
          {campioni.map((campione) => (
            <tr key={campione.id}>
              <th scope="row">
                <Link to={`/esperimenti/campioni/${campione.id}`}>{campione.nome}</Link>
              </th>
              <td>{DATA.format(new Date(campione.creato_il))}</td>
              <td>{`${campione.etichettate} di ${campione.voci}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Numero intero da 1 a 2000, oppure null se il testo non è valido. */
function leggiTentativi(testo: string): number | null {
  if (!/^\d+$/.test(testo)) {
    return null;
  }
  const numero = Number(testo);
  return numero >= 1 && numero <= 2000 ? numero : null;
}
