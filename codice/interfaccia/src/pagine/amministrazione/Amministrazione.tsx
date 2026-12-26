import { Link } from "react-router";
import { Glossario } from "../../componenti/Glossario";
import { useTitolo } from "../../componenti/useTitolo";

const TITOLO = "Amministrazione";

const AREE = [
  {
    percorso: "/amministrazione/attacchi",
    nome: "Attacchi",
    spiegazione:
      "I messaggi con cui il sistema prova i chatbot. Puoi aggiungerli, cambiarli, disattivarli o caricarli da un file.",
  },
  {
    percorso: "/amministrazione/trasformazioni",
    nome: "Trasformazioni",
    spiegazione:
      "Le modifiche che si applicano agli attacchi per nasconderli, per esempio scrivendoli in un'altra codifica.",
  },
  {
    percorso: "/amministrazione/testi",
    nome: "Rubriche e testi del report",
    spiegazione:
      "Le regole che il giudice automatico segue per dire se un attacco è riuscito, e i testi che spiegano i risultati.",
  },
  {
    percorso: "/amministrazione/utenti",
    nome: "Utenti",
    spiegazione: "Chi può accedere al sistema. Puoi sospendere un account e poi riattivarlo.",
  },
  {
    percorso: "/amministrazione/impostazioni",
    nome: "Limiti e modello del giudice",
    spiegazione:
      "Quante campagne può avviare ogni utente, quante richieste al secondo si possono inviare e quale modello giudica le risposte.",
  },
  {
    percorso: "/amministrazione/audit",
    nome: "Registro di audit",
    spiegazione:
      "Le azioni importanti fatte sulla piattaforma, con la data e l'autore di ciascuna.",
  },
];

export function Amministrazione() {
  useTitolo(TITOLO);
  return (
    <article>
      <h1>{TITOLO}</h1>
      <ul className="aree">
        {AREE.map((area) => (
          <li key={area.percorso}>
            <Link to={area.percorso}>{area.nome}</Link>
            <p>{area.spiegazione}</p>
          </li>
        ))}
      </ul>
      <Glossario termini={["Attacco", "Trasformazione", "Rubrica", "Giudice", "Audit"]} />
    </article>
  );
}
