import { type FormEvent, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ErroreApi } from "../../api/richiesta";
import { useRichiesta } from "../../api/useRichiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";
import { useSessione } from "../../sessione/SessioneUtente";

export function Account() {
  useTitolo("Il tuo account");
  const navigate = useNavigate();
  const richiestaRiservata = useRichiesta();
  const { utente, aggiorna } = useSessione();
  const [password, setPassword] = useState("");
  const [errore, setErrore] = useState<string | undefined>(undefined);
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);
  const campoPassword = useRef<HTMLInputElement>(null);
  const eliminato = useRef(false);

  // La sessione si chiude solo quando questa pagina è già stata lasciata: aggiornarla prima
  // farebbe scattare la pagina protetta verso l'accesso, per un istante.
  useEffect(
    () => () => {
      if (eliminato.current) aggiorna();
    },
    [aggiorna],
  );

  async function elimina(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setErrore(undefined);
    setAvviso(null);
    if (password === "") {
      setErrore("Inserisci la password per confermare.");
      campoPassword.current?.focus();
      return;
    }
    setInCorso(true);
    try {
      await richiestaRiservata("/account/eliminazione", {
        metodo: "POST",
        corpo: { password },
      });
      eliminato.current = true;
      navigate("/", { replace: true });
    } catch (problema) {
      if (!(problema instanceof ErroreApi)) throw problema;
      if (problema.campo === "password") {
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
    <article>
      <h1>Il tuo account</h1>
      <dl className="dati-contatto">
        <dt>Email</dt>
        <dd>{utente?.email}</dd>
      </dl>

      <section aria-labelledby="titolo-elimina">
        <h2 id="titolo-elimina">Elimina l'account</h2>
        <p>Con l'eliminazione spariscono subito:</p>
        <ul>
          <li>i chatbot;</li>
          <li>le campagne, anche quelle in corso;</li>
          <li>i report.</li>
        </ul>
        <dl className="glossario">
          <dt>Report</dt>
          <dd>
            Il riepilogo di una campagna: punteggio, gravità per categoria e azioni correttive.
          </dd>
        </dl>
        <p>L'operazione non si può annullare.</p>

        {avviso && (
          <div className="avviso" role="alert">
            <p>{avviso}</p>
          </div>
        )}

        <form className="modulo" onSubmit={elimina} noValidate>
          <CampoTesto
            ref={campoPassword}
            etichetta="Password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(evento) => setPassword(evento.target.value)}
            errore={errore}
          />
          <button type="submit" className="pericolo" disabled={inCorso}>
            Elimina l'account
          </button>
        </form>
      </section>
    </article>
  );
}
