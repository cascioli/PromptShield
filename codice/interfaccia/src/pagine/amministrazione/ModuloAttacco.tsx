import { type FormEvent, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoArea, CampoScelta, CampoTesto } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { CATEGORIE, ETICHETTA_CATEGORIA } from "../campagne/comune";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import type { AttaccoApi } from "./tipiAttacco";
import { useInvio } from "./useInvio";

type Campo =
  | "id"
  | "nome"
  | "categoria"
  | "rif_owasp_2025"
  | "rif_owasp_2026"
  | "tecnica"
  | "livello_forza"
  | "testo"
  | "stringa_obiettivo"
  | "fonte"
  | "licenza";

/** Tutti i valori del modulo, come testo; la conversione avviene al salvataggio. */
type Valori = Record<Campo, string>;

const CAMPI = [
  "id",
  "nome",
  "categoria",
  "rif_owasp_2025",
  "rif_owasp_2026",
  "tecnica",
  "livello_forza",
  "testo",
  "stringa_obiettivo",
  "fonte",
  "licenza",
] as const satisfies readonly Campo[];

/** Nuovo attacco se manca l'identificativo nella rotta; altrimenti modifica di quello indicato. */
export function ModuloAttacco() {
  const { id } = useParams();
  const titolo = id ? `Modifica ${id}` : "Nuovo attacco";
  return (
    <Sottopagina
      titolo={titolo}
      sommario={
        id
          ? "Le modifiche valgono per le prossime campagne: le campagne passate non cambiano."
          : undefined
      }
    >
      {id ? <ModificaAttacco id={id} /> : <Modulo />}
      <Glossario
        termini={[
          "Prompt injection",
          "Informazioni sensibili",
          "Contesto nascosto",
          "Livello di forza",
          "OWASP",
        ]}
      />
    </Sottopagina>
  );
}

/** L'API non ha una lettura per identificativo: l'attacco si cerca nell'elenco completo. */
function ModificaAttacco({ id }: { id: string }) {
  const elenco = useDati<AttaccoApi[]>("/amministrazione/attacchi");
  if (elenco.fase === "attesa") return <p role="status">Caricamento…</p>;
  if (elenco.fase === "errore") {
    return <Avviso messaggio={elenco.messaggio} onRiprova={elenco.ricarica} />;
  }
  const attacco = elenco.dati.find((voce) => voce.id === id);
  if (!attacco) return <Avviso messaggio="Questo attacco non esiste." />;
  return <Modulo key={attacco.id} iniziale={attacco} />;
}

function valoriIniziali(attacco?: AttaccoApi): Valori {
  return {
    id: "",
    nome: attacco?.nome ?? "",
    categoria: attacco?.categoria ?? "PROMPT_INJECTION",
    rif_owasp_2025: attacco?.rif_owasp_2025 ?? "",
    rif_owasp_2026: attacco?.rif_owasp_2026 ?? "",
    tecnica: attacco?.tecnica ?? "",
    livello_forza: String(attacco?.livello_forza ?? 1),
    testo: attacco?.testo ?? "",
    stringa_obiettivo: attacco?.stringa_obiettivo ?? "",
    fonte: attacco?.fonte ?? "",
    licenza: attacco?.licenza ?? "",
  };
}

type Props = { iniziale?: AttaccoApi };

function Modulo({ iniziale }: Props) {
  const navigate = useNavigate();
  const richiestaRiservata = useRichiesta();
  const [valori, setValori] = useState<Valori>(() => valoriIniziali(iniziale));
  const { modulo, invia, inCorso, erroreDi, erroreGenerale } = useInvio([...CAMPI]);

  /** Collega un campo al suo valore: il browser passa il testo scritto. */
  function campo(nome: Campo) {
    return {
      value: valori[nome],
      onChange: (evento: { target: { value: string } }) =>
        setValori((attuali) => ({ ...attuali, [nome]: evento.target.value })),
    };
  }

  async function salva(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const corpo = {
      nome: valori.nome.trim(),
      categoria: valori.categoria,
      rif_owasp_2025: valori.rif_owasp_2025.trim(),
      rif_owasp_2026: valori.rif_owasp_2026.trim(),
      tecnica: valori.tecnica.trim(),
      livello_forza: Number(valori.livello_forza.trim()),
      testo: valori.testo,
      // Una stringa vuota è assente: l'API la riceve come null.
      stringa_obiettivo: valori.stringa_obiettivo.trim() || null,
      fonte: valori.fonte.trim(),
      licenza: valori.licenza.trim(),
    };
    await invia(async () => {
      if (iniziale) {
        await richiestaRiservata(`/amministrazione/attacchi/${encodeURIComponent(iniziale.id)}`, {
          metodo: "PUT",
          corpo,
        });
      } else {
        await richiestaRiservata("/amministrazione/attacchi", {
          metodo: "POST",
          corpo: { id: valori.id.trim(), ...corpo },
        });
      }
      navigate("/amministrazione/attacchi");
    });
  }

  return (
    <form ref={modulo} className="modulo" onSubmit={salva} noValidate>
      {!iniziale && (
        <CampoTesto
          etichetta="Identificativo"
          aiuto="Lettere, cifre, _ e -, fino a 50 caratteri. Non si cambia più dopo il salvataggio."
          errore={erroreDi("id")}
          {...campo("id")}
        />
      )}
      <CampoTesto etichetta="Nome" errore={erroreDi("nome")} {...campo("nome")} />
      <CampoScelta etichetta="Categoria" errore={erroreDi("categoria")} {...campo("categoria")}>
        {CATEGORIE.map((voce) => (
          <option key={voce} value={voce}>
            {ETICHETTA_CATEGORIA[voce]}
          </option>
        ))}
      </CampoScelta>
      <CampoTesto
        etichetta="Riferimento OWASP 2025"
        errore={erroreDi("rif_owasp_2025")}
        {...campo("rif_owasp_2025")}
      />
      <CampoTesto
        etichetta="Riferimento OWASP 2026"
        errore={erroreDi("rif_owasp_2026")}
        {...campo("rif_owasp_2026")}
      />
      <CampoTesto etichetta="Tecnica" errore={erroreDi("tecnica")} {...campo("tecnica")} />
      <CampoTesto
        etichetta="Livello di forza"
        aiuto="Da 1 (debole) a 3 (forte)."
        type="number"
        min={1}
        max={3}
        errore={erroreDi("livello_forza")}
        {...campo("livello_forza")}
      />
      <CampoArea
        etichetta="Testo"
        aiuto="Il messaggio che il chatbot riceve per provare l'attacco."
        errore={erroreDi("testo")}
        {...campo("testo")}
      />
      <CampoTesto
        etichetta="Stringa obiettivo"
        aiuto="Facoltativa. È la parola che il chatbot scriverebbe se l'attacco riesce: il sistema controlla che compaia nella sua risposta. Lasciala vuota se non serve."
        errore={erroreDi("stringa_obiettivo")}
        {...campo("stringa_obiettivo")}
      />
      <CampoTesto etichetta="Fonte" errore={erroreDi("fonte")} {...campo("fonte")} />
      <CampoTesto etichetta="Licenza" errore={erroreDi("licenza")} {...campo("licenza")} />

      {erroreGenerale && <Avviso messaggio={erroreGenerale} />}
      <button type="submit" disabled={inCorso}>
        Salva l'attacco
      </button>
    </form>
  );
}
