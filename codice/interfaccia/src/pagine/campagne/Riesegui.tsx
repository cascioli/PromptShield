import { useState } from "react";
import { useNavigate } from "react-router";
import { useRichiesta } from "../../api/useRichiesta";
import { type CampagnaDettaglio, messaggioDi } from "./comune";

/** Pulsante che avvia una campagna uguale a quella indicata e ne apre la pagina. */
export function Riesegui({
  idCampagna,
  testo,
  nomeAccessibile,
}: {
  idCampagna: string;
  testo: string;
  nomeAccessibile?: string;
}) {
  const navigate = useNavigate();
  const richiestaRiservata = useRichiesta();
  const [inCorso, setInCorso] = useState(false);
  const [avviso, setAvviso] = useState<string | null>(null);

  async function riesegui() {
    setAvviso(null);
    setInCorso(true);
    try {
      const nuova = await richiestaRiservata<CampagnaDettaglio>(
        `/campagne/${idCampagna}/riesecuzione`,
        { metodo: "POST" },
      );
      navigate(`/campagne/${nuova.id}`);
    } catch (errore) {
      setInCorso(false);
      setAvviso(messaggioDi(errore));
    }
  }

  return (
    <>
      <button
        type="button"
        className="secondario"
        aria-label={nomeAccessibile}
        onClick={riesegui}
        disabled={inCorso}
      >
        {testo}
      </button>
      {avviso && (
        <div className="avviso" role="alert">
          <p>{avviso}</p>
        </div>
      )}
    </>
  );
}
