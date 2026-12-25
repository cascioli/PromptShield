import { type FormEvent, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ErroreApi, richiesta } from "../../api/richiesta";
import { CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import { useSessione } from "../../sessione/SessioneUtente";

type Errori = { email?: string; password?: string; termini?: string };

export function Registrazione() {
  useTitolo("Registrati");
  const navigate = useNavigate();
  const { aggiorna } = useSessione();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accettato, setAccettato] = useState(false);
  const [errori, setErrori] = useState<Errori>({});
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const campoEmail = useRef<HTMLInputElement>(null);
  const campoPassword = useRef<HTMLInputElement>(null);
  const casellaTermini = useRef<HTMLInputElement>(null);

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setAvviso(null);
    setErrori(
      accettato
        ? {}
        : { termini: "Per creare l'account devi accettare i termini d'uso e l'informativa." },
    );
    if (!accettato) {
      casellaTermini.current?.focus();
      return;
    }
    setInCorso(true);
    try {
      await richiesta("/account/registrazione", {
        metodo: "POST",
        corpo: { email, password, accetta_termini: true },
      });
      await richiesta("/account/accesso", { metodo: "POST", corpo: { email, password } });
      await aggiorna();
      navigate("/bersagli");
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      if (errore.campo === "email") {
        setErrori({ email: errore.message });
        campoEmail.current?.focus();
      } else if (errore.campo === "password") {
        setErrori({ password: errore.message });
        campoPassword.current?.focus();
      } else {
        setAvviso(errore.message);
      }
    } finally {
      setInCorso(false);
    }
  }

  return (
    <article className="pagina-stretta">
      <h1>Registrati</h1>
      <p className="sommario">Crea un account per testare i tuoi chatbot.</p>

      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}

      <form className="modulo" onSubmit={invia} noValidate>
        <CampoTesto
          ref={campoEmail}
          etichetta="Email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(evento) => setEmail(evento.target.value)}
          errore={errori.email}
        />
        <CampoTesto
          ref={campoPassword}
          etichetta="Password"
          type="password"
          autoComplete="new-password"
          aiuto="Deve avere almeno 12 caratteri."
          value={password}
          onChange={(evento) => setPassword(evento.target.value)}
          errore={errori.password}
        />
        <div className="campo">
          <label className="casella">
            <input
              ref={casellaTermini}
              type="checkbox"
              checked={accettato}
              onChange={(evento) => setAccettato(evento.target.checked)}
              aria-invalid={errori.termini ? true : undefined}
              aria-describedby={errori.termini ? "errore-termini" : undefined}
            />
            <span>
              Accetto i{" "}
              <a href="/termini" target="_blank" rel="noopener noreferrer">
                termini d'uso
              </a>{" "}
              e l'
              <a href="/informativa" target="_blank" rel="noopener noreferrer">
                informativa sulla privacy
              </a>
              .
            </span>
          </label>
          {errori.termini && <ErroreCampo id="errore-termini" messaggio={errori.termini} />}
        </div>
        <button type="submit" disabled={inCorso}>
          Crea account
        </button>
      </form>
    </article>
  );
}
