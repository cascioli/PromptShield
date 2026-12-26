import { Link } from "react-router";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";

export function Esperimenti() {
  useTitolo("Esperimenti");
  return (
    <article>
      <h1>Esperimenti</h1>
      <p className="sommario">
        Gli esperimenti servono a vedere come cambia il comportamento del chatbot dimostrativo,
        quello che PromptShield usa per le prove, quando si modificano le sue difese.
      </p>
      <ul>
        <li>
          <Link to="/esperimenti/difese">Difese del chatbot dimostrativo</Link>: attiva o disattiva
          le difese e applica la scelta al chatbot.
        </li>
        <li>
          <Link to="/esperimenti/campioni">Campioni etichettati</Link>
          <p>
            Un campione è un insieme di tentativi che etichetti a mano, per misurare quanto il
            giudice automatico si accorda con te.
          </p>
        </li>
        <li>
          <Link to="/esperimenti/confronti">Esperimenti comparativi</Link>
          <p>
            Un esperimento ripete la stessa campagna con difese diverse e mostra in una tabella
            quanti attacchi riescono con ognuna.
          </p>
        </li>
      </ul>
      <Glossario termini={["Tentativo", "Giudice"]} />
    </article>
  );
}
