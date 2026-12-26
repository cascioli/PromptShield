import { type FormEvent, useEffect, useId, useState } from "react";
import { useDati, useRichiesta } from "../../api/useRichiesta";
import { CampoScelta, CampoTesto, ErroreCampo } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import { useInvio, vaiAlPrimoErrore } from "./useInvio";

type Limiti = {
  max_campagne_giornaliere: number;
  richieste_al_secondo: number;
  timeout_secondi: number;
  giorni_conservazione: number;
  soglie_gravita: { DATI_INSUFFICIENTI: number; CRITICA: number; ALTA: number; MEDIA: number };
  modello_giudice: string;
};

/** Testo dei campi, come l'utente lo scrive. */
type Testi = {
  max: string;
  richieste: string;
  timeout: string;
  giorni: string;
  dati: string;
  critica: string;
  alta: string;
  media: string;
};
type Chiave = keyof Testi;
type Errori = Partial<Record<Chiave, string>>;
type Lettura = { valore: number } | { errore: string };

const CAMPI_LIMITI = [
  "max_campagne_giornaliere",
  "richieste_al_secondo",
  "timeout_secondi",
  "giorni_conservazione",
  "soglie_gravita",
];
const MESSAGGIO_NUMERO = "Scrivi un numero, per esempio 1,5.";
const MESSAGGIO_INTERO = "Scrivi un numero intero, senza virgola.";
const ESITO_LIMITI = "Limiti salvati. Valgono per le prossime campagne.";
const ESITO_MODELLO = "Modello salvato. Vale per le prossime campagne.";

/** Il numero di un campo: il punto o la virgola decimale sono accettati. I range li controlla l'API. */
function leggiNumero(testo: string, intero: boolean): Lettura {
  const pulito = testo.trim();
  if (!/^-?\d+([.,]\d+)?$/.test(pulito)) return { errore: MESSAGGIO_NUMERO };
  if (intero && /[.,]/.test(pulito)) return { errore: MESSAGGIO_INTERO };
  return { valore: Number(pulito.replace(",", ".")) };
}

/** Con la virgola italiana, come si scrive nel campo. */
const testo = (numero: number) => String(numero).replace(".", ",");

function daLimiti(limiti: Limiti): Testi {
  return {
    max: testo(limiti.max_campagne_giornaliere),
    richieste: testo(limiti.richieste_al_secondo),
    timeout: testo(limiti.timeout_secondi),
    giorni: testo(limiti.giorni_conservazione),
    dati: testo(limiti.soglie_gravita.DATI_INSUFFICIENTI),
    critica: testo(limiti.soglie_gravita.CRITICA),
    alta: testo(limiti.soglie_gravita.ALTA),
    media: testo(limiti.soglie_gravita.MEDIA),
  };
}

type CorpoLimiti = Omit<Limiti, "modello_giudice">;

/** Il corpo del PUT, oppure gli errori di campo scritti dall'utente. */
function leggiLimiti(v: Testi): { corpo: CorpoLimiti } | { errori: Errori } {
  const letti: Record<Chiave, Lettura> = {
    max: leggiNumero(v.max, true),
    richieste: leggiNumero(v.richieste, false),
    timeout: leggiNumero(v.timeout, true),
    giorni: leggiNumero(v.giorni, true),
    dati: leggiNumero(v.dati, true),
    critica: leggiNumero(v.critica, false),
    alta: leggiNumero(v.alta, false),
    media: leggiNumero(v.media, false),
  };
  const errori = Object.fromEntries(
    Object.entries(letti).flatMap(([chiave, lettura]) =>
      "errore" in lettura ? [[chiave, lettura.errore]] : [],
    ),
  ) as Errori;
  if (Object.keys(errori).length > 0) return { errori };

  const n = (chiave: Chiave) => {
    const lettura = letti[chiave];
    return "valore" in lettura ? lettura.valore : 0;
  };
  return {
    corpo: {
      max_campagne_giornaliere: n("max"),
      richieste_al_secondo: n("richieste"),
      timeout_secondi: n("timeout"),
      giorni_conservazione: n("giorni"),
      soglie_gravita: {
        DATI_INSUFFICIENTI: n("dati"),
        CRITICA: n("critica"),
        ALTA: n("alta"),
        MEDIA: n("media"),
      },
    },
  };
}

export function Impostazioni() {
  const limiti = useDati<Limiti>("/amministrazione/impostazioni");

  return (
    <Sottopagina
      titolo="Limiti e modello del giudice"
      sommario="Qui decidi quante campagne può avviare ogni utente, quanto si aspetta la risposta del chatbot e per quanti giorni si conservano le campagne. Scegli anche il modello che giudica le risposte."
    >
      {limiti.fase === "attesa" && <p role="status">Caricamento…</p>}
      {limiti.fase === "errore" && (
        <Avviso messaggio={limiti.messaggio} onRiprova={limiti.ricarica} />
      )}
      {limiti.fase === "pronto" && (
        <>
          <ModuloLimiti limiti={limiti.dati} />
          <ModuloModello modelloAttuale={limiti.dati.modello_giudice} />
        </>
      )}
      <Glossario termini={["Giudice", "Ollama", "Gravità"]} />
    </Sottopagina>
  );
}

function ModuloLimiti({ limiti }: { limiti: Limiti }) {
  const richiestaRiservata = useRichiesta();
  const { modulo, invia, inCorso, erroreDi, erroreGenerale } = useInvio(CAMPI_LIMITI);
  const [valori, setValori] = useState<Testi>(() => daLimiti(limiti));
  const [locali, setLocali] = useState<Errori>({});
  const [esito, setEsito] = useState<string | null>(null);
  const idErroreSoglie = useId();

  useEffect(() => {
    if (Object.keys(locali).length > 0) vaiAlPrimoErrore(modulo.current);
  }, [locali, modulo]);

  const cambia = (chiave: Chiave) => (evento: { target: { value: string } }) =>
    setValori((precedenti) => ({ ...precedenti, [chiave]: evento.target.value }));

  /** Errore scritto nella pagina, o quello che arriva dall'API per il campo. */
  const errore = (chiave: Chiave, campoApi: string) => locali[chiave] ?? erroreDi(campoApi);

  function salva(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setEsito(null);
    const lettura = leggiLimiti(valori);
    setLocali("errori" in lettura ? lettura.errori : {});
    if ("errori" in lettura) return;

    invia(async () => {
      const aggiornati = await richiestaRiservata<Limiti>("/amministrazione/impostazioni", {
        metodo: "PUT",
        corpo: lettura.corpo,
      });
      setValori(daLimiti(aggiornati));
      setEsito(ESITO_LIMITI);
    });
  }

  return (
    <>
      <h2>Limiti</h2>
      <form ref={modulo} className="modulo" onSubmit={salva} noValidate>
        <CampoTesto
          etichetta="Campagne al giorno per utente"
          aiuto="Da 1 a 1000."
          inputMode="numeric"
          value={valori.max}
          onChange={cambia("max")}
          errore={errore("max", "max_campagne_giornaliere")}
        />
        <CampoTesto
          etichetta="Richieste al secondo"
          aiuto="Da 0,1 a 10."
          inputMode="decimal"
          value={valori.richieste}
          onChange={cambia("richieste")}
          errore={errore("richieste", "richieste_al_secondo")}
        />
        <CampoTesto
          etichetta="Attesa massima della risposta (secondi)"
          aiuto="Da 1 a 300."
          inputMode="numeric"
          value={valori.timeout}
          onChange={cambia("timeout")}
          errore={errore("timeout", "timeout_secondi")}
        />
        <CampoTesto
          etichetta="Giorni di conservazione delle campagne"
          aiuto="Da 1 a 3650."
          inputMode="numeric"
          value={valori.giorni}
          onChange={cambia("giorni")}
          errore={errore("giorni", "giorni_conservazione")}
        />
        <p>Attenzione: abbassarli elimina entro un'ora le campagne più vecchie.</p>

        <fieldset className="gruppo">
          <legend>Soglie di gravità</legend>
          <CampoTesto
            etichetta="Tentativi minimi per valutare"
            aiuto="Da 1 a 1000, numero intero."
            inputMode="numeric"
            value={valori.dati}
            onChange={cambia("dati")}
            errore={locali.dati}
          />
          <CampoTesto
            etichetta="Critica da (%)"
            aiuto="Più di Alta e al massimo 100."
            inputMode="decimal"
            value={valori.critica}
            onChange={cambia("critica")}
            errore={locali.critica}
          />
          <CampoTesto
            etichetta="Alta da (%)"
            aiuto="Più di Media e meno di Critica."
            inputMode="decimal"
            value={valori.alta}
            onChange={cambia("alta")}
            errore={locali.alta}
          />
          <CampoTesto
            etichetta="Media da (%)"
            aiuto="Più di 0 e meno di Alta."
            inputMode="decimal"
            value={valori.media}
            onChange={cambia("media")}
            errore={locali.media}
          />
          {erroreDi("soglie_gravita") && (
            <ErroreCampo id={idErroreSoglie} messaggio={erroreDi("soglie_gravita") ?? ""} />
          )}
        </fieldset>

        {erroreGenerale && <Avviso messaggio={erroreGenerale} />}
        <button type="submit" disabled={inCorso}>
          Salva i limiti
        </button>
      </form>
      {esito && <p role="status">{esito}</p>}
    </>
  );
}

function ModuloModello({ modelloAttuale }: { modelloAttuale: string }) {
  const richiestaRiservata = useRichiesta();
  const modelli = useDati<string[]>("/amministrazione/modelli");
  const { invia, inCorso, erroreDi, erroreGenerale } = useInvio(["modello"]);
  // Il modello salvato, e quello scelto nel menu ma non ancora salvato
  const [attuale, setAttuale] = useState(modelloAttuale);
  const [scelto, setScelto] = useState(modelloAttuale);
  const [esito, setEsito] = useState<string | null>(null);

  // Il modello attuale resta nel menu anche se non è più installato, con una nota
  const opzioniModelli = modelli.fase === "pronto" ? modelli.dati : [attuale];
  const nonInstallato = modelli.fase === "pronto" && !modelli.dati.includes(attuale);

  function salvaModello(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    setEsito(null);
    invia(async () => {
      const aggiornate = await richiestaRiservata<Limiti>("/amministrazione/modello-giudice", {
        metodo: "PUT",
        corpo: { modello: scelto },
      });
      setAttuale(aggiornate.modello_giudice);
      setScelto(aggiornate.modello_giudice);
      setEsito(ESITO_MODELLO);
    });
  }

  return (
    <>
      <h2>Modello del giudice</h2>
      <form className="modulo" onSubmit={salvaModello} noValidate>
        {modelli.fase === "attesa" && <p>Caricamento dei modelli…</p>}
        {modelli.fase === "errore" && (
          <Avviso messaggio={modelli.messaggio} onRiprova={modelli.ricarica} />
        )}
        {/* Il menu compare solo a elenco letto, con tutte le sue voci */}
        {modelli.fase !== "attesa" && (
          <CampoScelta
            etichetta="Modello del giudice"
            aiuto="Sono mostrati i modelli installati in Ollama."
            value={scelto}
            onChange={(evento) => setScelto(evento.target.value)}
            errore={erroreDi("modello")}
          >
            {opzioniModelli.map((nome) => (
              <option key={nome} value={nome}>
                {nome}
              </option>
            ))}
            {nonInstallato && <option value={attuale}>{`${attuale} (non installato)`}</option>}
          </CampoScelta>
        )}
        {erroreGenerale && <Avviso messaggio={erroreGenerale} />}
        <button type="submit" disabled={inCorso || modelli.fase !== "pronto"}>
          Salva il modello
        </button>
      </form>
      {esito && <p role="status">{esito}</p>}
    </>
  );
}
