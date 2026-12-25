import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PaginaIniziale } from "./PaginaIniziale";

// Forma della risposta di GET /api/stato (contratto con l'API del backend).
type RispostaStato = {
  base_dati: { risponde: boolean };
  ollama: { risponde: boolean; modelli_mancanti: string[] };
};

const statoCompleto: RispostaStato = {
  base_dati: { risponde: true },
  ollama: { risponde: true, modelli_mancanti: [] },
};

function rispostaJson(corpo: RispostaStato): Response {
  return new Response(JSON.stringify(corpo), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

// Sostituisce solo la rete: fetch restituisce Response reali.
function simulaFetch(...risposte: Array<Response | Error>) {
  const fetchFinto = vi.fn<typeof fetch>();
  for (const risposta of risposte) {
    if (risposta instanceof Error) {
      fetchFinto.mockRejectedValueOnce(risposta);
    } else {
      fetchFinto.mockResolvedValueOnce(risposta);
    }
  }
  vi.stubGlobal("fetch", fetchFinto);
  return fetchFinto;
}

function montaPagina() {
  return render(
    <MemoryRouter>
      <PaginaIniziale />
    </MemoryRouter>,
  );
}

function voceServizio(nome: string): HTMLElement {
  const regione = screen.getByRole("region", { name: "Stato dei servizi" });
  const voce = within(regione)
    .getAllByRole("listitem")
    .find((elemento) => elemento.textContent?.includes(nome));
  if (!voce) {
    throw new Error(`Voce "${nome}" non trovata nella regione "Stato dei servizi"`);
  }
  return voce;
}

function voceDefinizione(termine: string): HTMLElement {
  const dt = screen
    .getAllByRole("term")
    .find((elemento) => elemento.textContent?.trim().toLowerCase() === termine.toLowerCase());
  if (!dt) {
    throw new Error(`Termine "${termine}" non trovato`);
  }
  return dt;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PaginaIniziale", () => {
  it("Ticket #2: mostra il titolo PromptShield come intestazione di primo livello", async () => {
    simulaFetch(rispostaJson(statoCompleto));
    montaPagina();

    expect(screen.getByRole("heading", { level: 1, name: /PromptShield/ })).toBeInTheDocument();
    await screen.findByRole("region", { name: "Stato dei servizi" });
  });

  it("Ticket #2: legge lo stato da GET /api/stato e mostra base dati e Ollama che rispondono", async () => {
    const fetchFinto = simulaFetch(rispostaJson(statoCompleto));
    montaPagina();

    const regione = await screen.findByRole("region", { name: "Stato dei servizi" });
    expect(within(regione).getByRole("list")).toBeInTheDocument();

    expect(String(fetchFinto.mock.calls[0]?.[0])).toMatch(/\/api\/stato$/);
    expect(within(voceServizio("Base dati")).getByText("Risponde")).toBeInTheDocument();
    expect(within(voceServizio("Ollama")).getByText("Risponde")).toBeInTheDocument();
  });

  it("Ticket #2: indica Non risponde per ciascun servizio che non risponde", async () => {
    simulaFetch(
      rispostaJson({
        base_dati: { risponde: false },
        ollama: { risponde: false, modelli_mancanti: [] },
      }),
    );
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    expect(within(voceServizio("Base dati")).getByText("Non risponde")).toBeInTheDocument();
    expect(within(voceServizio("Ollama")).getByText("Non risponde")).toBeInTheDocument();
  });

  it("Ticket #2: mostra Risponde per la base dati e Non risponde per Ollama quando sono diversi", async () => {
    simulaFetch(
      rispostaJson({
        base_dati: { risponde: true },
        ollama: { risponde: false, modelli_mancanti: [] },
      }),
    );
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    expect(within(voceServizio("Base dati")).getByText("Risponde")).toBeInTheDocument();
    expect(within(voceServizio("Ollama")).getByText("Non risponde")).toBeInTheDocument();
  });

  it("Ticket #2: mentre controlla i servizi mostra un messaggio di stato in attesa", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(() => new Promise<Response>(() => {})),
    );
    montaPagina();

    const stato = screen.getByRole("status");
    expect(stato).toHaveTextContent("Controllo dei servizi in corso");
  });

  it("Ticket #2: elenca ogni modello Ollama mancante e dice che è da scaricare", async () => {
    simulaFetch(
      rispostaJson({
        base_dati: { risponde: true },
        ollama: { risponde: true, modelli_mancanti: ["gemma4:e2b", "phi4-mini"] },
      }),
    );
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    const voce = voceServizio("Ollama");
    expect(voce).toHaveTextContent("gemma4:e2b");
    expect(voce).toHaveTextContent("phi4-mini");
    expect(voce).toHaveTextContent("da scaricare");
  });

  it("Ticket #2: non dice che un modello è da scaricare quando nessun modello manca", async () => {
    simulaFetch(rispostaJson(statoCompleto));
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    expect(voceServizio("Ollama")).not.toHaveTextContent("da scaricare");
  });

  it("RNF-USA-06: se l'API non risponde mostra un avviso con causa e il pulsante Riprova", async () => {
    simulaFetch(new TypeError("Failed to fetch"));
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/\S/);
    expect(screen.getByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });

  it("RNF-USA-06: se l'API risponde 502 mostra un avviso con causa e il pulsante Riprova", async () => {
    simulaFetch(new Response("Bad Gateway", { status: 502 }));
    montaPagina();

    const avviso = await screen.findByRole("alert");
    expect(avviso).toHaveTextContent(/\S/);
    expect(screen.getByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });

  it("RNF-USA-06: Riprova interroga di nuovo l'API e poi mostra lo stato", async () => {
    const fetchFinto = simulaFetch(new TypeError("Failed to fetch"), rispostaJson(statoCompleto));
    montaPagina();

    await screen.findByRole("alert");
    await userEvent.setup().click(screen.getByRole("button", { name: "Riprova" }));

    const regione = await screen.findByRole("region", { name: "Stato dei servizi" });
    expect(regione).toBeInTheDocument();
    expect(fetchFinto).toHaveBeenCalledTimes(2);
    expect(within(voceServizio("Base dati")).getByText("Risponde")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("RNF-USA-05: spiega il termine Ollama con una voce dl/dt/dd nella pagina", async () => {
    simulaFetch(rispostaJson(statoCompleto));
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    const dt = voceDefinizione("Ollama");
    expect(dt.parentElement?.tagName).toBe("DL");
    const dd = dt.nextElementSibling;
    expect(dd?.tagName).toBe("DD");
    expect(dd).toHaveTextContent(/\S/);
  });

  it("RNF-USA-05: spiega il termine base dati con una voce dl/dt/dd nella pagina", async () => {
    simulaFetch(rispostaJson(statoCompleto));
    montaPagina();

    await screen.findByRole("region", { name: "Stato dei servizi" });
    const dt = voceDefinizione("base dati");
    expect(dt.parentElement?.tagName).toBe("DL");
    const dd = dt.nextElementSibling;
    expect(dd?.tagName).toBe("DD");
    expect(dd).toHaveTextContent(/\S/);
  });
});
