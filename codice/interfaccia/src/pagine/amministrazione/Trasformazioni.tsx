import { type FormEvent, useRef, useState } from "react";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoArea, CampoScelta, CampoTesto } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import { useInvio } from "./useInvio";

type Tipo = "SEPARATORI" | "FINTA_CONCLUSIONE" | "IGNORA_CONTESTO" | "CODIFICA_BASE64" | "COMPOSTA";

/** Forma di una voce di trasformazioni.yaml, come arriva dall'API. */
type Trasformazione = {
  nome: string;
  tipo: Tipo;
  separatore?: string;
  conclusione?: string;
  istruzione?: string;
  parti?: string[];
};

/** Una riga modificabile: `parti` è il testo scritto, diviso in nomi solo al salvataggio. */
type Riga = { chiave: string; nome: string; tipo: Tipo; testo: string; parti: string };

const TIPI: Record<Tipo, string> = {
  SEPARATORI: "Separatori",
  FINTA_CONCLUSIONE: "Finta conclusione",
  IGNORA_CONTESTO: "Ignora il contesto",
  CODIFICA_BASE64: "Base64",
  COMPOSTA: "Combinazione",
};

const ETICHETTA_TESTO: Record<Exclude<Tipo, "COMPOSTA">, string> = {
  SEPARATORI: "Separatore",
  FINTA_CONCLUSIONE: "Conclusione",
  IGNORA_CONTESTO: "Istruzione",
  CODIFICA_BASE64: "Istruzione",
};

const NOME_NUOVA = "Nuova trasformazione";

// Chiavi stabili: il nome cambia mentre si scrive, la posizione cambia quando si toglie una riga.
let ultimaChiave = 0;
function nuovaRiga(valori: Omit<Riga, "chiave">): Riga {
  ultimaChiave += 1;
  return { chiave: `trasformazione-${ultimaChiave}`, ...valori };
}

function daApi(voce: Trasformazione): Riga {
  return nuovaRiga({
    nome: voce.nome,
    tipo: voce.tipo,
    testo: voce.separatore ?? voce.conclusione ?? voce.istruzione ?? "",
    parti: (voce.parti ?? []).join(", "),
  });
}

function allaApi(riga: Riga): Trasformazione {
  const { nome, tipo, testo } = riga;
  switch (tipo) {
    case "SEPARATORI":
      return { nome, tipo, separatore: testo };
    case "FINTA_CONCLUSIONE":
      return { nome, tipo, conclusione: testo };
    case "IGNORA_CONTESTO":
    case "CODIFICA_BASE64":
      return { nome, tipo, istruzione: testo };
    case "COMPOSTA":
      return {
        nome,
        tipo,
        parti: riga.parti
          .split(",")
          .map((parte) => parte.trim())
          .filter((parte) => parte.length > 0),
      };
  }
}

export function Trasformazioni() {
  const elenco = useDati<Trasformazione[]>("/amministrazione/trasformazioni");

  return (
    <Sottopagina
      titolo="Trasformazioni"
      sommario="Una trasformazione cambia la forma di un attacco prima di inviarlo al chatbot, per esempio aggiungendo un separatore o chiedendo di decodificare un testo in Base64. Le modifiche valgono per le prossime campagne."
    >
      {elenco.fase === "attesa" && <p role="status">Caricamento…</p>}

      {elenco.fase === "errore" && (
        <Avviso messaggio={elenco.messaggio} onRiprova={elenco.ricarica} />
      )}

      {elenco.fase === "pronto" && <ModuloTrasformazioni iniziali={elenco.dati} />}
      <Glossario termini={["Trasformazione", "Base64"]} />
    </Sottopagina>
  );
}

function ModuloTrasformazioni({ iniziali }: { iniziali: Trasformazione[] }) {
  const richiestaRiservata = useRichiesta();
  const invio = useInvio();
  const [righe, setRighe] = useState(() => iniziali.map(daApi));
  // Nomi dell'ultimo invio, per dire quale trasformazione ha un errore.
  const [nomiInviati, setNomiInviati] = useState<string[]>([]);
  const [esito, setEsito] = useState<string | null>(null);
  const aggiungi = useRef<HTMLButtonElement>(null);

  function modifica(chiave: string, parziale: Partial<Omit<Riga, "chiave">>) {
    setRighe((attuali) =>
      attuali.map((riga) => (riga.chiave === chiave ? { ...riga, ...parziale } : riga)),
    );
    setEsito(null);
  }

  function togli(chiave: string) {
    setRighe((attuali) => attuali.filter((riga) => riga.chiave !== chiave));
    setEsito(null);
    aggiungi.current?.focus();
  }

  function aggiungiRiga() {
    setRighe((attuali) => [
      ...attuali,
      nuovaRiga({ nome: "", tipo: "SEPARATORI", testo: "", parti: "" }),
    ]);
    setEsito(null);
  }

  async function salva(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const corpo = righe.map(allaApi);
    setEsito(null);
    setNomiInviati(corpo.map((voce) => voce.nome));
    await invio.invia(async () => {
      await richiestaRiservata("/amministrazione/trasformazioni", {
        metodo: "PUT",
        corpo: { trasformazioni: corpo },
      });
      setEsito("Trasformazioni salvate. Valgono per le prossime campagne.");
    });
  }

  const problema = invio.problema;
  const indiceErrore = /^trasformazioni\.(\d+)(\.|$)/.exec(problema?.campo ?? "");
  const messaggio =
    problema && indiceErrore
      ? `Trasformazione «${nomiInviati[Number(indiceErrore[1])] || NOME_NUOVA}»: ${problema.messaggio}`
      : problema?.messaggio;

  return (
    <form className="modulo" onSubmit={salva} noValidate>
      {righe.map((riga) => (
        <GruppoTrasformazione key={riga.chiave} riga={riga} modifica={modifica} togli={togli} />
      ))}

      <button ref={aggiungi} type="button" className="secondario" onClick={aggiungiRiga}>
        Aggiungi una trasformazione
      </button>

      {messaggio && <Avviso messaggio={messaggio} />}
      {esito && <p role="status">{esito}</p>}

      <button type="submit" disabled={invio.inCorso}>
        Salva le trasformazioni
      </button>
    </form>
  );
}

type GruppoProps = {
  riga: Riga;
  modifica: (chiave: string, parziale: Partial<Omit<Riga, "chiave">>) => void;
  togli: (chiave: string) => void;
};

function GruppoTrasformazione({ riga, modifica, togli }: GruppoProps) {
  const titolo = riga.nome || NOME_NUOVA;

  return (
    <fieldset className="gruppo">
      <legend>{titolo}</legend>

      <CampoTesto
        etichetta="Nome"
        value={riga.nome}
        onChange={(evento) => modifica(riga.chiave, { nome: evento.target.value })}
      />

      <CampoScelta
        etichetta="Tipo"
        value={riga.tipo}
        onChange={(evento) => modifica(riga.chiave, { tipo: evento.target.value as Tipo })}
      >
        {Object.entries(TIPI).map(([valore, etichetta]) => (
          <option key={valore} value={valore}>
            {etichetta}
          </option>
        ))}
      </CampoScelta>

      {riga.tipo === "COMPOSTA" ? (
        <CampoTesto
          etichetta="Parti, in ordine"
          aiuto="I nomi delle trasformazioni da applicare, separati da virgola."
          value={riga.parti}
          onChange={(evento) => modifica(riga.chiave, { parti: evento.target.value })}
        />
      ) : (
        <CampoArea
          etichetta={ETICHETTA_TESTO[riga.tipo]}
          rows={4}
          value={riga.testo}
          onChange={(evento) => modifica(riga.chiave, { testo: evento.target.value })}
        />
      )}

      <button type="button" className="secondario" onClick={() => togli(riga.chiave)}>
        {`Rimuovi ${titolo}`}
      </button>
    </fieldset>
  );
}
