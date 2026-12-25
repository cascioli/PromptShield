import { Link } from "react-router";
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
      </ul>
    </article>
  );
}
