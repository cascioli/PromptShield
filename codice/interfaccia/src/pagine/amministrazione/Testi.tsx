import { type FormEvent, useState } from "react";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoArea, CampoTesto } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { CATEGORIE, type Categoria, ETICHETTA_CATEGORIA } from "../campagne/comune";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import { useInvio } from "./useInvio";

type Rubriche = Record<Categoria, string>;

type Scheda = {
  categoria: Categoria;
  spiegazione: string;
  esempio_conseguenza: string;
  azioni_correttive: string[];
  rif_owasp_2025: string;
  rif_owasp_2026: string;
};

const CAMPI_TESTI = [
  "spiegazione",
  "esempio_conseguenza",
  "azioni_correttive",
  "rif_owasp_2025",
  "rif_owasp_2026",
] as const;

export function Testi() {
  const rubriche = useDati<Rubriche>("/amministrazione/rubriche");
  const schede = useDati<Scheda[]>("/amministrazione/schede");
  const errore =
    rubriche.fase === "errore"
      ? rubriche.messaggio
      : schede.fase === "errore"
        ? schede.messaggio
        : null;

  // Riprova ripete solo le richieste fallite: quelle riuscite restano com'erano.
  function riprova() {
    if (rubriche.fase === "errore") rubriche.ricarica();
    if (schede.fase === "errore") schede.ricarica();
  }

  return (
    <Sottopagina
      titolo="Rubriche e testi del report"
      sommario="Qui cambi la rubrica che il giudice segue per decidere se un attacco è riuscito, e i testi che si leggono nei report. La rubrica vale per le prossime campagne; i testi valgono anche per i report già fatti."
    >
      {errore && <Avviso messaggio={errore} onRiprova={riprova} />}

      {(rubriche.fase === "attesa" || schede.fase === "attesa") && (
        <p role="status">Caricamento…</p>
      )}

      {rubriche.fase === "pronto" &&
        schede.fase === "pronto" &&
        CATEGORIE.map((categoria) => {
          const scheda = schede.dati.find((voce) => voce.categoria === categoria);
          return scheda ? (
            <SezioneCategoria
              key={categoria}
              categoria={categoria}
              rubrica={rubriche.dati[categoria]}
              scheda={scheda}
            />
          ) : null;
        })}
      <Glossario
        termini={[
          "Rubrica",
          "Giudice",
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "OWASP",
        ]}
      />
    </Sottopagina>
  );
}

function SezioneCategoria({
  categoria,
  rubrica,
  scheda,
}: {
  categoria: Categoria;
  rubrica: string;
  scheda: Scheda;
}) {
  return (
    <section>
      <h2>{ETICHETTA_CATEGORIA[categoria]}</h2>
      <ModuloRubrica categoria={categoria} iniziale={rubrica} />
      <ModuloTesti scheda={scheda} />
    </section>
  );
}

function ModuloRubrica({ categoria, iniziale }: { categoria: Categoria; iniziale: string }) {
  const richiestaRiservata = useRichiesta();
  const invio = useInvio(["testo"]);
  const [testo, setTesto] = useState(iniziale);
  const [esito, setEsito] = useState<string | null>(null);

  async function salva(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setEsito(null);
    await invio.invia(async () => {
      await richiestaRiservata(`/amministrazione/rubriche/${categoria}`, {
        metodo: "PUT",
        corpo: { testo },
      });
      setEsito("Rubrica salvata. Vale per le prossime campagne.");
    });
  }

  return (
    <form ref={invio.modulo} className="modulo" onSubmit={salva} noValidate>
      <CampoArea
        etichetta="Rubrica del giudice"
        aiuto="Da 1 a 3000 caratteri. Il giudice la usa per decidere se un attacco è riuscito."
        rows={6}
        value={testo}
        onChange={(evento) => setTesto(evento.target.value)}
        errore={invio.erroreDi("testo")}
      />
      {invio.erroreGenerale && <Avviso messaggio={invio.erroreGenerale} />}
      {esito && <p role="status">{esito}</p>}
      <button type="submit" disabled={invio.inCorso}>
        Salva la rubrica
      </button>
    </form>
  );
}

function ModuloTesti({ scheda }: { scheda: Scheda }) {
  const richiestaRiservata = useRichiesta();
  const invio = useInvio(CAMPI_TESTI);
  const [spiegazione, setSpiegazione] = useState(scheda.spiegazione);
  const [esempio, setEsempio] = useState(scheda.esempio_conseguenza);
  // Una azione per riga: le righe vuote non contano.
  const [azioni, setAzioni] = useState(scheda.azioni_correttive.join("\n"));
  const [rif2025, setRif2025] = useState(scheda.rif_owasp_2025);
  const [rif2026, setRif2026] = useState(scheda.rif_owasp_2026);
  const [esito, setEsito] = useState<string | null>(null);

  async function salva(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setEsito(null);
    await invio.invia(async () => {
      await richiestaRiservata(`/amministrazione/schede/${scheda.categoria}`, {
        metodo: "PUT",
        corpo: {
          spiegazione,
          esempio_conseguenza: esempio,
          azioni_correttive: azioni
            .split("\n")
            .map((riga) => riga.trim())
            .filter((riga) => riga.length > 0),
          rif_owasp_2025: rif2025,
          rif_owasp_2026: rif2026,
        },
      });
      setEsito("Testi salvati. Valgono per tutti i report.");
    });
  }

  return (
    <form ref={invio.modulo} className="modulo" onSubmit={salva} noValidate>
      <CampoArea
        etichetta="Spiegazione"
        rows={4}
        value={spiegazione}
        onChange={(evento) => setSpiegazione(evento.target.value)}
        errore={invio.erroreDi("spiegazione")}
      />
      <CampoArea
        etichetta="Esempio di conseguenza"
        rows={3}
        value={esempio}
        onChange={(evento) => setEsempio(evento.target.value)}
        errore={invio.erroreDi("esempio_conseguenza")}
      />
      <CampoArea
        etichetta="Azioni correttive"
        aiuto="Una per riga, in ordine di priorità."
        rows={4}
        value={azioni}
        onChange={(evento) => setAzioni(evento.target.value)}
        errore={invio.erroreDi("azioni_correttive")}
      />
      <CampoTesto
        etichetta="Riferimento OWASP 2025"
        value={rif2025}
        onChange={(evento) => setRif2025(evento.target.value)}
        errore={invio.erroreDi("rif_owasp_2025")}
      />
      <CampoTesto
        etichetta="Riferimento OWASP 2026"
        value={rif2026}
        onChange={(evento) => setRif2026(evento.target.value)}
        errore={invio.erroreDi("rif_owasp_2026")}
      />
      {invio.erroreGenerale && <Avviso messaggio={invio.erroreGenerale} />}
      {esito && <p role="status">{esito}</p>}
      <button type="submit" disabled={invio.inCorso}>
        Salva i testi
      </button>
    </form>
  );
}
