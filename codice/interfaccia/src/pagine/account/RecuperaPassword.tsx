import { type FormEvent, useState } from "react";
import { ErroreApi, richiesta } from "../../api/richiesta";
import { CampoTesto } from "../../componenti/CampoTesto";
import { useTitolo } from "../../componenti/useTitolo";

export function RecuperaPassword() {
  useTitolo("Recupera la password");
  const [email, setEmail] = useState("");
  const [messaggio, setMessaggio] = useState<string | null>(null);
  const [avviso, setAvviso] = useState<string | null>(null);
  const [inCorso, setInCorso] = useState(false);

  async function invia(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setAvviso(null);
    setInCorso(true);
    try {
      const risposta = await richiesta<{ messaggio: string }>("/account/recupero", {
        metodo: "POST",
        corpo: { email },
      });
      setMessaggio(risposta.messaggio);
    } catch (errore) {
      if (!(errore instanceof ErroreApi)) throw errore;
      setAvviso(errore.message);
    } finally {
      setInCorso(false);
    }
  }

  return (
    <article className="pagina-stretta">
      <h1>Recupera la password</h1>
      <p className="sommario">
        Scrivi l'email del tuo account: ti invieremo un link per sceglierne una nuova.
      </p>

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
        <button type="submit" disabled={inCorso}>
          Invia il link
        </button>
      </form>

      {messaggio !== null && <p role="status">{messaggio}</p>}
    </article>
  );
}
