import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ErroreApi, richiesta } from "../../api/richiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";

const MESSAGGIO_LINK_INCOMPLETO = "Il link è incompleto. Chiedine un altro.";

type Fase =
  { fase: "modulo" } | { fase: "riuscita" } | { fase: "link-non-valido"; messaggio: string };

/** Il token sta dopo `#`: il browser non lo invia al server, quindi non finisce nei log del server. */
function leggiToken(hash: string): string | null {
  return new URLSearchParams(hash.slice(1)).get("token") || null;
}

export function ReimpostaPassword() {
  useTitolo("Scegli una nuova password");
  const { pathname, hash } = useLocation();
  const navigate = useNavigate();
  const [token] = useState(() => leggiToken(hash));
  const [fase, setFase] = useState<Fase>(() =>
    token === null
      ? { fase: "link-non-valido", messaggio: MESSAGGIO_LINK_INCOMPLETO }
      : { fase: "modulo" },
  );
  const [password, setPassword] = useState("");
  const [errore, setErrore] = useState<string | undefined>(undefined);
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const campoPassword = useRef<HTMLInputElement>(null);

  // Il token non deve restare nella barra degli indirizzi: il valore letto sopra basta per tutta la pagina
  useEffect(() => {
    if (hash !== "") navigate(pathname, { replace: true });
  }, [hash, navigate, pathname]);

  /** Il modulo, o il pulsante premuto, scompare: il fuoco va sul titolo, non a inizio pagina. */
  function mostra(nuova: Fase) {
    setFase(nuova);
    titolo.current?.focus();
  }

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (token === null) return;
    setErrore(undefined);
    setAvviso(null);
    setInCorso(true);
    try {
      await richiesta("/account/reimpostazione", {
        metodo: "POST",
        corpo: { token, password },
      });
      mostra({ fase: "riuscita" });
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      if (problema.codice === "LINK_NON_VALIDO") {
        mostra({ fase: "link-non-valido", messaggio: problema.message });
      } else if (problema.campo === "password") {
        // Il link resta valido: con una password corretta si può riprovare
        setErrore(problema.message);
        campoPassword.current?.focus();
      } else {
        setAvviso(problema.message);
      }
    } finally {
      setInCorso(false);
    }
  }

  return (
    <article className="pagina-stretta">
      <h1 ref={titolo} tabIndex={-1}>
        Scegli una nuova password
      </h1>

      {fase.fase === "riuscita" && (
        <>
          <p role="status">Password cambiata.</p>
          <p>
            <Link className="pulsante" to="/accesso">
              Accedi
            </Link>
          </p>
        </>
      )}

      {fase.fase === "link-non-valido" && (
        <>
          <div className="avviso" role="alert">
            <p>{fase.messaggio}</p>
          </div>
          <p>
            <Link className="pulsante" to="/recupera-password">
              Chiedi un nuovo link
            </Link>
          </p>
        </>
      )}

      {fase.fase === "modulo" && (
        <>
          {avviso && (
            <div className="avviso" role="alert">
              <p>{avviso}</p>
            </div>
          )}
          <form className="modulo" onSubmit={invia} noValidate>
            <CampoTesto
              ref={campoPassword}
              etichetta="Nuova password"
              type="password"
              autoComplete="new-password"
              aiuto="Deve avere almeno 12 caratteri."
              value={password}
              onChange={(evento) => setPassword(evento.target.value)}
              errore={errore}
            />
            <button type="submit" disabled={inCorso}>
              Salva la password
            </button>
          </form>
        </>
      )}
    </article>
  );
}
