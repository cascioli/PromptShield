import { expect, type Page } from "@playwright/test";

/** I termini tecnici che l'interfaccia può mostrare, dal GLOSSARY e dal glossario della specifica. */
const TERMINI = [
  /prompt injection/i,
  /informazioni sensibili/i,
  /contesto nascosto/i,
  /system prompt/i,
  /\bcanary\b/i,
  /\bendpoint\b/i,
  /\bURL\b/,
  /\bJSON\b/,
  /\bYAML\b/,
  /\bCSV\b/,
  /\bDNS\b/,
  /\bOllama\b/,
  /\bOWASP\b/,
  /\bASR\b/,
  /\bpunteggio\b/i,
  /\bgravità/i,
  /\bgiudice\b/i,
  /\brubric(a|he)\b/i,
  /\btrasformazion[ei]\b/i,
  /\bvariant[ei]\b/i,
  /\blivello di forza\b/i,
  /\bintensità/i,
  /\bripetizioni\b/i,
  /\btentativ[oi]\b(?! di accesso)/i,
  /non determinat[oi]/i,
  /\bkappa\b/i,
  /\bseme\b/i,
  /\bbase64\b/i,
  /\bintestazion[ei]\b/i,
  /percorso della risposta/i,
  /\bspotlighting\b/i,
  /\bsandwich\b/i,
  /\baudit\b/i,
  /\bsospesa\b/i,
  /\binterrotta\b/i,
  /\bcookie\b/i,
  /\bhash\b/i,
  /\besperimento comparativo\b/i,
  /\bconfigurazion[ei] di difesa\b/i,
  /\bcatalogo\b/i,
];

/** RNF-USA-05: ogni termine tecnico scritto nella pagina ha una spiegazione nella stessa pagina. */
export async function terminiSpiegati(pagina: Page): Promise<void> {
  const { testo, voci, frasi } = await pagina.evaluate(() => {
    const principale = document.querySelector("main");
    if (!principale) throw new Error("manca main");
    // I testi degli attacchi e delle risposte sono dati, non parole dell'interfaccia
    const dati = [...principale.querySelectorAll<HTMLElement>("pre, .testo-grezzo")];
    const prima = dati.map((nodo) => nodo.style.display);
    for (const nodo of dati) nodo.style.display = "none";
    // biome-ignore lint/performance/useDomNodeTextContent: servono gli a capo tra i blocchi e solo il testo visibile
    const visibile = principale.innerText;
    dati.forEach((nodo, i) => {
      nodo.style.display = prima[i] ?? "";
    });
    const conAiuto = [...principale.querySelectorAll<HTMLInputElement>("[aria-describedby]")]
      .filter((campo) => campo.getAttribute("aria-describedby")?.includes("-aiuto"))
      .flatMap((campo) => [...(campo.labels ?? [])]);
    return {
      testo: visibile,
      voci: [
        ...principale.querySelectorAll(".glossario dt"),
        // Nel report ogni categoria ha una sezione che dice che cos'è (RF-REP-04)
        ...principale.querySelectorAll(".categoria-report > h2"),
        ...conAiuto,
      ].map((nodo) => nodo.textContent ?? ""),
      frasi: visibile.split(/(?<=[.:])\s|\n/),
    };
  });
  const senzaSpiegazione = TERMINI.filter((termine) => {
    if (!termine.test(testo)) return false;
    if (voci.some((voce) => termine.test(voce))) return false;
    // "X è…", "X, cioè…", "X misura…", con il termine completato da una o due parole: "X di Cohen"
    const spiega = new RegExp(
      `(${termine.source})( [\\wà-ù]+){0,2}(,? cioè| è (un|il|lo|la|l'|formato)| sono |,? misura| indica)` +
        // oppure la spiegazione tra parentesi: "intestazioni (…)"
        `|(${termine.source})( [\\wà-ù]+){0,2} \\([^)]{15,}\\)`,
      "i",
    );
    return !frasi.some((frase) => spiega.test(frase));
  }).map((termine) => testo.match(termine)?.[0]);
  expect(senzaSpiegazione, `termini senza spiegazione su ${pagina.url()}`).toEqual([]);
}
