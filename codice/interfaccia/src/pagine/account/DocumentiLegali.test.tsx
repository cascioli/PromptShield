import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Applicazione } from "../../Applicazione";
import { simulaRete } from "../../prove/rete";

const URL_CONTATTO = "GET /api/account/contatto";
// Forma di GET /api/account/contatto (RF-ADM-02): la durata di conservazione è configurata
// dall'amministratore, con 90 giorni come valore iniziale.
const contattoDiProva = {
  titolare: "Titolare di prova",
  contatto: "privacy@esempio.test",
  giorni_conservazione: 90,
};

function montaApplicazione(percorso: string) {
  return render(
    <MemoryRouter initialEntries={[percorso]}>
      <Applicazione />
    </MemoryRouter>,
  );
}

function testoPagina(): HTMLElement {
  return screen.getByRole("main");
}

/** Testo della sezione Conservazione: dal suo titolo di secondo livello al successivo. */
async function testoConservazione(): Promise<string> {
  const titolo = await screen.findByRole("heading", { level: 2, name: /conservazione/i });
  const testi: string[] = [];
  let voce = titolo.nextElementSibling;
  while (voce && voce.tagName !== "H2") {
    testi.push(voce.textContent ?? "");
    voce = voce.nextElementSibling;
  }
  return testi.join(" ");
}

describe("Termini d'uso (/termini)", () => {
  it("RNF-VIN-02: mostra il titolo Termini d'uso e dice che testare chatbot senza autorizzazione è vietato", async () => {
    simulaRete();
    montaApplicazione("/termini");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Termini d'uso" }),
    ).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/vietat/i);
    expect(testoPagina()).toHaveTextContent(/senza autorizzazione/i);
  });

  it("RNF-VIN-02: dice che la violazione porta alla sospensione dell'account", async () => {
    simulaRete();
    montaApplicazione("/termini");

    await screen.findByRole("heading", { level: 1, name: "Termini d'uso" });
    expect(testoPagina()).toHaveTextContent(/sospensione/i);
  });

  it("Ticket #4: dice che il risultato è probabilistico e non offre alcuna garanzia", async () => {
    simulaRete();
    montaApplicazione("/termini");

    await screen.findByRole("heading", { level: 1, name: "Termini d'uso" });
    expect(testoPagina()).toHaveTextContent(/probabilist/i);
    expect(testoPagina()).toHaveTextContent(/nessuna garanzia/i);
  });
});

describe("Informativa sulla privacy (/informativa)", () => {
  it("RNF-RIS-03: mostra il titolo Informativa sulla privacy", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Informativa sulla privacy" }),
    ).toBeInTheDocument();
  });

  it("RNF-RIS-03 (artt. 13-14 GDPR): ha una sezione su finalità e base giuridica", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { name: /finalit|base giuridica/i }),
    ).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/base giuridica/i);
  });

  it("RNF-RIS-03 (artt. 13-14 GDPR): ha una sezione sui dati raccolti, con email e data e ora di accettazione", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { name: /dati (raccolti|trattati)/i }),
    ).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/email/i);
    expect(testoPagina()).toHaveTextContent(/data e ora/i);
  });

  it("RF-ACC-01 / RNF-RIS-03: ha una sezione sui destinatari: nessun servizio esterno, messaggi solo al chatbot scelto", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /destinatari/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/nessun servizio esterno/i);
    expect(testoPagina()).toHaveTextContent(/chatbot (scelto|selezionato) dall'utente/i);
  });

  it("RNF-RIS-03: ha una sezione sulla conservazione: 90 giorni per le campagne, cancellazione entro 30 giorni backup inclusi", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /conservazione/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/90 giorni/i);
    expect(testoPagina()).toHaveTextContent(/30 giorni/i);
    expect(testoPagina()).toHaveTextContent(/backup/i);
  });

  it("RNF-RIS-03 (art. 13-14 GDPR): elenca i diritti della persona: accesso, rettifica, cancellazione, limitazione, portabilità, opposizione", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /diritti/i })).toBeInTheDocument();
    const testo = testoPagina();
    expect(testo).toHaveTextContent(/accesso/i);
    expect(testo).toHaveTextContent(/rettifica/i);
    expect(testo).toHaveTextContent(/cancellazione/i);
    expect(testo).toHaveTextContent(/limitazione/i);
    expect(testo).toHaveTextContent(/portabilit/i);
    expect(testo).toHaveTextContent(/opposizione/i);
  });

  it("RNF-RIS-03 (art. 13-14 GDPR): indica il diritto di reclamo al Garante per la protezione dei dati personali", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /reclamo|garante/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/Garante per la protezione dei dati personali/i);
  });

  it("RNF-RIS-03 (art. 13 GDPR): dice se il conferimento dei dati è obbligatorio", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /conferimento/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/obbligatori/i);
  });

  it("RNF-RIS-03 (art. 22 GDPR): dichiara che non c'è un processo decisionale automatizzato", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { name: /processo decisionale|decision/i }),
    ).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/nessun processo decisionale automatizzato/i);
  });

  it("RNF-RIS-03 (artt. 44-49 GDPR): dichiara che non ci sono trasferimenti fuori dall'Unione europea", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByRole("heading", { name: /trasferiment/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/nessun trasferimento/i);
    expect(testoPagina()).toHaveTextContent(/Unione europea|UE/);
  });

  it("RNF-RIS-03 (art. 13 GDPR): mostra titolare e contatto letti da GET /api/account/contatto", async () => {
    const rete = simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    expect(await screen.findByText("Titolare di prova")).toBeInTheDocument();
    expect(screen.getByText("privacy@esempio.test")).toBeInTheDocument();
    expect(rete.di(URL_CONTATTO).length).toBeGreaterThan(0);
  });

  it.each([
    { giorni: 365, testo: "365 giorni" },
    { giorni: 90, testo: "90 giorni" },
  ])(
    "RNF-RIS-03, RF-ADM-02: con $giorni giorni di conservazione dall'API l'informativa dice «$testo»",
    async ({ giorni, testo }) => {
      simulaRete({
        [URL_CONTATTO]: { stato: 200, corpo: { ...contattoDiProva, giorni_conservazione: giorni } },
      });
      montaApplicazione("/informativa");

      expect(await screen.findByText("Titolare di prova")).toBeInTheDocument();
      expect(await testoConservazione()).toContain(testo);
      expect(testoPagina()).toHaveTextContent(testo);
    },
  );

  it("RNF-RIS-03, RF-ADM-02: con 365 giorni l'informativa non dice più 90 giorni", async () => {
    simulaRete({
      [URL_CONTATTO]: { stato: 200, corpo: { ...contattoDiProva, giorni_conservazione: 365 } },
    });
    montaApplicazione("/informativa");

    expect(await screen.findByText("Titolare di prova")).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/365 giorni/);
    expect(testoPagina()).not.toHaveTextContent(/90 giorni/);
  });

  it("RNF-RIS-03, RF-ADM-02: con 1 giorno la frase è «1 giorno», senza il plurale", async () => {
    simulaRete({
      [URL_CONTATTO]: { stato: 200, corpo: { ...contattoDiProva, giorni_conservazione: 1 } },
    });
    montaApplicazione("/informativa");

    expect(await screen.findByText("Titolare di prova")).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/\b1 giorno\b/);
    expect(testoPagina()).not.toHaveTextContent(/\b1 giorni\b/);
  });

  it("RNF-USA-06, RF-ADM-02: se il contatto non si carica l'informativa dice 90 giorni, salvo una durata diversa scelta dall'amministratore", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 500 } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { level: 2, name: /conservazione/i }),
    ).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/90 giorni/);
    expect(testoPagina()).toHaveTextContent(/salvo una durata diversa scelta dall'amministratore/);
  });

  it("RNF-RIS-03, RF-ADM-03: la sezione Conservazione dice che il registro degli accessi e delle azioni non ha una scadenza", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    const conservazione = await testoConservazione();
    expect(conservazione).toMatch(/registro/i);
    expect(conservazione).toMatch(/non ha una scadenza/i);
  });

  it("RNF-RIS-03, RF-ACC-04: la sezione Conservazione dice che, dopo l'eliminazione dell'account, le voci del registro restano senza nome e senza dettagli", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 200, corpo: contattoDiProva } });
    montaApplicazione("/informativa");

    const conservazione = await testoConservazione();
    expect(conservazione).toMatch(/senza il tuo nome/i);
    expect(conservazione).toMatch(/senza dettagli/i);
  });

  it("RNF-USA-06: se il contatto non si carica il testo resta leggibile e un messaggio lo dice", async () => {
    simulaRete({ [URL_CONTATTO]: { stato: 500 } });
    montaApplicazione("/informativa");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Informativa sulla privacy" }),
    ).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: /conservazione/i })).toBeInTheDocument();
    expect(testoPagina()).toHaveTextContent(/90 giorni/i);
    expect(
      await screen.findByText(
        /non è stato possibile caricare il contatto|contatto.*non.*caricat|impossibile caricare.*contatto/i,
      ),
    ).toBeInTheDocument();
  });
});
