import { useEffect, useState } from "react";
import { richiesta } from "../../api/richiesta";

type Contatto = { titolare: string; contatto: string };

type Vista = { fase: "attesa" } | { fase: "pronto"; contatto: Contatto } | { fase: "errore" };

export function TitolareContatto() {
  const [vista, setVista] = useState<Vista>({ fase: "attesa" });

  useEffect(() => {
    let attiva = true;
    richiesta<Contatto>("/account/contatto").then(
      (contatto) => {
        if (attiva) setVista({ fase: "pronto", contatto });
      },
      () => {
        if (attiva) setVista({ fase: "errore" });
      },
    );
    return () => {
      attiva = false;
    };
  }, []);

  return (
    <section aria-labelledby="titolare">
      <h2 id="titolare">Titolare e contatto</h2>
      <p>
        Il titolare è chi decide come e perché usare i dati. Per domande o per esercitare i tuoi
        diritti scrivi a:
      </p>
      {vista.fase === "attesa" && <p role="status">Caricamento del contatto…</p>}
      {vista.fase === "pronto" && (
        <dl className="dati-contatto">
          <dt>Titolare</dt>
          <dd>{vista.contatto.titolare}</dd>
          <dt>Contatto</dt>
          <dd>{vista.contatto.contatto}</dd>
        </dl>
      )}
      {vista.fase === "errore" && (
        <div className="avviso" role="alert">
          <p>Non è stato possibile caricare il contatto. Riprova più tardi o ricarica la pagina.</p>
        </div>
      )}
    </section>
  );
}
