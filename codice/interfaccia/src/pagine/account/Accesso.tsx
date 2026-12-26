import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErroreApi, richiesta } from "../../api/richiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import { useSessione } from "../../sessione/SessioneUtente";

export function Accesso() {
  useTitolo("Accedi");
  const navigate = useNavigate();
  const { aggiorna } = useSessione();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setAvviso(null);
    setInCorso(true);
    try {
      await richiesta("/account/accesso", { metodo: "POST", corpo: { email, password } });
      await aggiorna();
      navigate("/bersagli");
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setAvviso(errore.message);
    } finally {
      setInCorso(false);
    }
  }

  return (
    <article className="pagina-stretta">
      <h1>Accedi</h1>
      <p className="sommario">Entra nel tuo account per gestire i chatbot da testare.</p>

      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}

      <form className="modulo" onSubmit={invia} noValidate>
        <CampoTesto
          etichetta="Email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(evento) => setEmail(evento.target.value)}
        />
        <CampoTesto
          etichetta="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(evento) => setPassword(evento.target.value)}
        />
        <p>
          <Link to="/recupera-password">Password dimenticata?</Link>
        </p>
        <button type="submit" disabled={inCorso}>
          Accedi
        </button>
      </form>
    </article>
  );
}
