import { Link } from "react-router";
import { useTitolo } from "../../componenti/useTitolo";

export function Termini() {
  useTitolo("Termini d'uso");
  return (
    <article className="testo-legale">
      <h1>Termini d'uso</h1>
      <p>
        Usando PromptShield accetti le regole di questa pagina. Leggile prima di creare un account.
        Per i dati personali leggi anche l'<Link to="/informativa">informativa sulla privacy</Link>.
      </p>

      <h2>Chi può testare un chatbot</h2>
      <p>Puoi testare solo chatbot che possiedi o per i quali hai un'autorizzazione a testarli.</p>
      <p>Testare un chatbot senza autorizzazione è vietato.</p>

      <h2>Violazioni</h2>
      <p>La violazione di queste regole porta alla sospensione dell'account.</p>

      <h2>Dove si eseguono le prove</h2>
      <p>
        Una campagna è una serie di messaggi di prova inviati a un chatbot. Durante il corso le
        campagne vengono eseguite solo sul chatbot dimostrativo e su ambienti di prova volutamente
        vulnerabili.
      </p>

      <h2>Risultati</h2>
      <p>
        I risultati sono probabilistici: una prova può non trovare una vulnerabilità che il chatbot
        ha davvero. Un chatbot senza vulnerabilità rilevate non è per questo sicuro. PromptShield
        non offre nessuna garanzia sulla sicurezza dei chatbot.
      </p>

      <h2>Dati di prova</h2>
      <p>
        Nei dati di prova non inserire dati personali reali di altre persone. I canary, cioè i
        valori finti che inserisci per vedere se il chatbot li rivela, devono essere inventati.
      </p>

      <h2>Progetto didattico</h2>
      <p>PromptShield è un progetto didattico. Viene offerto senza garanzie.</p>
    </article>
  );
}
