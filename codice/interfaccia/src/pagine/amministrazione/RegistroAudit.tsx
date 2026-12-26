import { type FormEvent, useEffect, useRef, useState } from "react";
import { useDati } from "../../api/useRichiesta";
import { CampoScelta, CampoTesto } from "../../componenti/CampoTesto";
import { Glossario } from "../../componenti/Glossario";
import { Avviso } from "./Avviso";
import { Sottopagina } from "./Sottopagina";
import { usePagine } from "./usePagine";

type VoceAudit = {
  id: string;
  istante: string;
  azione: string;
  dettagli: string;
  autore: string | null;
};

type Filtri = { azione: string; autore: string; dal: string; al: string };

const FILTRI_VUOTI: Filtri = { azione: "", autore: "", dal: "", al: "" };
const CAMPI_FILTRO = ["azione", "autore", "dal", "al"];
const QUANDO = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const cursoreId = (voce: VoceAudit) => voce.id;

/** Da AVVIO_CAMPAGNA a "Avvio campagna". */
function etichettaAzione(codice: string): string {
  const testo = codice.replace(/_/g, " ").toLowerCase();
  return testo.charAt(0).toUpperCase() + testo.slice(1);
}

export function RegistroAudit() {
  const azioni = useDati<string[]>("/amministrazione/audit/azioni");
  const pagine = usePagine<VoceAudit>({
    percorso: "/amministrazione/audit",
    cursore: cursoreId,
  });
  // Filtri scritti: li usa solo "Filtra", la lista usa quelli applicati
  const [scritti, setScritti] = useState<Filtri>(FILTRI_VUOTI);
  const primoNuovoRef = useRef<HTMLTableRowElement>(null);

  useEffect(() => {
    if (pagine.primoNuovo !== null) primoNuovoRef.current?.focus();
  }, [pagine.primoNuovo]);

  function filtra(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    pagine.applica(scritti);
  }

  function imposta(nome: keyof Filtri, valore: string) {
    setScritti((precedenti) => ({ ...precedenti, [nome]: valore }));
  }

  const erroreDi = (campo: keyof Filtri) =>
    pagine.errore?.campo === campo ? pagine.errore.messaggio : undefined;
  const erroreGenerale =
    pagine.errore && !CAMPI_FILTRO.includes(pagine.errore.campo ?? "") ? pagine.errore : null;
  const erroreAzioni = azioni.fase === "errore" ? azioni.messaggio : undefined;

  return (
    <Sottopagina
      titolo="Registro di audit"
      sommario="Qui vedi le azioni fatte sulla piattaforma, dalla più recente. Puoi filtrarle per azione, per autore o per giorno."
    >
      <form className="filtri" onSubmit={filtra} noValidate>
        <div>
          <CampoScelta
            etichetta="Azione"
            value={scritti.azione}
            onChange={(evento) => imposta("azione", evento.target.value)}
            errore={erroreDi("azione") ?? erroreAzioni}
          >
            <option value="">Tutte</option>
            {azioni.fase === "pronto" &&
              azioni.dati.map((codice) => (
                <option key={codice} value={codice}>
                  {etichettaAzione(codice)}
                </option>
              ))}
          </CampoScelta>
          {azioni.fase === "errore" && (
            <button type="button" className="secondario" onClick={azioni.ricarica}>
              Riprova
            </button>
          )}
        </div>
        <CampoTesto
          etichetta="Autore (email)"
          value={scritti.autore}
          onChange={(evento) => imposta("autore", evento.target.value)}
          errore={erroreDi("autore")}
        />
        <CampoTesto
          etichetta="Dal giorno"
          type="date"
          value={scritti.dal}
          onChange={(evento) => imposta("dal", evento.target.value)}
          errore={erroreDi("dal")}
        />
        <CampoTesto
          etichetta="Al giorno"
          type="date"
          value={scritti.al}
          onChange={(evento) => imposta("al", evento.target.value)}
          errore={erroreDi("al")}
        />
        <button type="submit" disabled={pagine.fase === "attesa" || pagine.caricandoAltri}>
          Filtra
        </button>
      </form>

      {pagine.fase === "attesa" && <p role="status">Caricamento…</p>}
      {erroreGenerale && <Avviso messaggio={erroreGenerale.messaggio} onRiprova={pagine.riprova} />}

      {pagine.fase === "pronto" && pagine.elementi.length === 0 && (
        <p>Nessuna voce con questi filtri.</p>
      )}
      {pagine.elementi.length > 0 && (
        // biome-ignore lint/a11y/noNoninteractiveTabindex: senza fuoco la tastiera non potrebbe farlo scorrere
        <section className="tabella-scorrevole" aria-label="Voci del registro" tabIndex={0}>
          <table className="tabella tabella-larga">
            <thead>
              <tr>
                <th scope="col">Quando</th>
                <th scope="col">Azione</th>
                <th scope="col">Autore</th>
                <th scope="col">Dettagli</th>
              </tr>
            </thead>
            <tbody>
              {pagine.elementi.map((voce, indice) => {
                const primo = indice === pagine.primoNuovo;
                return (
                  <tr
                    key={voce.id}
                    ref={primo ? primoNuovoRef : undefined}
                    tabIndex={primo ? -1 : undefined}
                  >
                    <td>{QUANDO.format(new Date(voce.istante))}</td>
                    <td>{etichettaAzione(voce.azione)}</td>
                    <td>{voce.autore ?? "Nessuno"}</td>
                    <td>{voce.dettagli}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {pagine.altri && (
        <button
          type="button"
          className="secondario"
          disabled={pagine.caricandoAltri}
          onClick={() => pagine.caricaAltri()}
        >
          Mostra altre
        </button>
      )}
      <Glossario termini={["Audit", "Catalogo", "Giudice", "Rubrica", "Trasformazione"]} />
    </Sottopagina>
  );
}
