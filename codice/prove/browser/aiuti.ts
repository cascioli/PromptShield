import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Locator, type Page } from "@playwright/test";

/** Livelli A e AA di WCAG 2.0 e 2.1 (RNF-USA-07). */
const REGOLE = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

/** Bersaglio dimostrativo dello stack, raggiungibile solo dal backend. */
export const CHATBOT = {
  url: "http://chatbot:8000/chat",
  modello_richiesta: '{"message": "{{prompt}}"}',
  percorso_risposta: "reply",
};

export function nuovaEmail(): string {
  return `prova-${crypto.randomUUID()}@example.org`;
}
export const PASSWORD = "una password lunga di prova";

/** RNF-USA-07: nessuna violazione nell'analisi automatica, nello stato in cui è la pagina. */
export async function senzaViolazioni(pagina: Page): Promise<void> {
  const esito = await new AxeBuilder({ page: pagina }).withTags(REGOLE).analyze();
  expect(
    esito.violations.map(({ id, help, nodes }) => ({ id, help, nodi: nodes.map((n) => n.html) })),
    `axe su ${pagina.url()}`,
  ).toEqual([]);
}

/** WCAG 1.4.10 (320 px) e RNF-USA-08 (360 px): la pagina non scorre in orizzontale e non taglia testo. */
export async function leggibileA(pagina: Page, larghezza: number): Promise<void> {
  const prima = pagina.viewportSize();
  await pagina.setViewportSize({ width: larghezza, height: 740 });
  const difetti = await pagina.evaluate(() => {
    const trovati: string[] = [];
    const bordo = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth > bordo) {
      trovati.push(`la pagina è larga ${document.documentElement.scrollWidth} px su ${bordo}`);
    }
    for (const elemento of document.querySelectorAll<HTMLElement>("main *, header *, footer *")) {
      const stile = getComputedStyle(elemento);
      const nascosto = stile.position === "absolute" && stile.clipPath !== "none";
      if (nascosto || !elemento.checkVisibility()) continue;
      const taglia = stile.overflowX === "hidden" || stile.overflowX === "clip";
      if (taglia && elemento.scrollWidth > elemento.clientWidth + 1 && elemento.textContent) {
        trovati.push(`testo tagliato: ${elemento.outerHTML.slice(0, 120)}`);
      }
      const haTesto = [...elemento.childNodes].some((n) => n.nodeType === 3 && n.nodeValue?.trim());
      const scorre = elemento.closest(".tabella-scorrevole, pre, textarea, select, .salta");
      if (haTesto && !scorre) {
        const { left, right } = elemento.getBoundingClientRect();
        if (left < -1 || right > bordo + 1) {
          trovati.push(`fuori dallo schermo: ${elemento.outerHTML.slice(0, 120)}`);
        }
        if (Number.parseFloat(stile.fontSize) < 12) {
          trovati.push(`carattere sotto 12 px: ${elemento.outerHTML.slice(0, 120)}`);
        }
      }
    }
    return trovati;
  });
  expect(difetti, `${pagina.url()} a ${larghezza} px`).toEqual([]);
  if (prima) await pagina.setViewportSize(prima);
}

/** Le intestazioni delle tabelle si leggono: nessuna parola è spezzata a metà tra due righe. */
export async function paroleIntere(pagina: Page): Promise<void> {
  const spezzate = await pagina.evaluate(() => {
    const trovate: string[] = [];
    for (const cella of document.querySelectorAll(".tabella th")) {
      const testi = document.createTreeWalker(cella, NodeFilter.SHOW_TEXT);
      for (let testo = testi.nextNode(); testo; testo = testi.nextNode()) {
        // Oltre 20 lettere sono nomi scritti dall'utente, che possono andare a capo
        for (const parola of (testo.textContent ?? "").matchAll(/\p{L}+/gu)) {
          if (parola[0].length > 20) continue;
          const tratto = document.createRange();
          tratto.setStart(testo, parola.index);
          tratto.setEnd(testo, parola.index + parola[0].length);
          const righe = new Set([...tratto.getClientRects()].map((r) => Math.round(r.top)));
          if (righe.size > 1) trovate.push(parola[0]);
        }
      }
    }
    return trovate;
  });
  expect(spezzate, `parole spezzate nelle tabelle di ${pagina.url()}`).toEqual([]);
}

/** WCAG 1.4.12: con la spaziatura del testo aumentata non si perde contenuto. */
export async function leggibileConSpaziatura(pagina: Page): Promise<void> {
  // La Content Security Policy vieta gli stili scritti nella pagina: si passa dal foglio di stile
  await pagina.evaluate(() => {
    const foglio = new CSSStyleSheet();
    foglio.replaceSync(`* { line-height: 1.5 !important; letter-spacing: 0.12em !important;
      word-spacing: 0.16em !important; } p { margin-bottom: 2em !important; }`);
    document.adoptedStyleSheets = [foglio];
  });
  await leggibileA(pagina, 360);
  await pagina.evaluate(() => {
    document.adoptedStyleSheets = [];
  });
}

/** Safari su Mac salta i link con il solo Tab: li raggiunge con Opzione+Tab, come WebKit. */
function tab(pagina: Page): string {
  const webkit = pagina.context().browser()?.browserType().name() === "webkit";
  return webkit && process.platform === "darwin" ? "Alt+Tab" : "Tab";
}

/** L'elemento con il fuoco si riconosce a vista (WCAG 2.4.7) ed è dentro lo schermo. */
async function fuocoVisibile(pagina: Page): Promise<void> {
  // Lo scorrimento verso l'elemento può arrivare un fotogramma dopo il fuoco
  await expect
    .poll(() => fuocoNascosto(pagina), {
      message: `fuoco non visibile su ${pagina.url()}`,
      timeout: 2_000,
    })
    .toBeNull();
}

function fuocoNascosto(pagina: Page): Promise<string | null> {
  return pagina.evaluate(() => {
    const attivo = document.activeElement;
    if (!attivo || attivo === document.body) return null;
    const stile = getComputedStyle(attivo);
    const { top, bottom, left, right, width } = attivo.getBoundingClientRect();
    const bordo = stile.outlineStyle !== "none" && Number.parseFloat(stile.outlineWidth) > 0;
    const dentro = width > 0 && bottom > 0 && right > 0 && top < innerHeight && left < innerWidth;
    return bordo && dentro ? null : attivo.outerHTML.slice(0, 160);
  });
}

/**
 * Preme Tab, o Maiusc+Tab se l'elemento sta prima, finché il fuoco ci arriva: mai il mouse e mai
 * `focus()`. Non si fa il giro oltre l'ultimo elemento: lì Firefox esce dalla pagina.
 */
export async function raggiungi(pagina: Page, elemento: Locator): Promise<void> {
  await expect(elemento).toBeVisible();
  for (let passi = 0; passi < 150; passi += 1) {
    const dove = await elemento.evaluate((nodo) => {
      const attivo = document.activeElement;
      if (nodo === attivo) return "qui";
      const prima =
        attivo && attivo.compareDocumentPosition(nodo) & Node.DOCUMENT_POSITION_PRECEDING;
      return prima ? "prima" : "dopo";
    });
    if (dove === "qui") return;
    await pagina.keyboard.press(dove === "prima" ? `Shift+${tab(pagina)}` : tab(pagina));
    await fuocoVisibile(pagina);
  }
  throw new Error(`Con Tab non si raggiunge ${elemento} su ${pagina.url()}`);
}

/** Tab attraversa tutta la pagina: ogni elemento interattivo si raggiunge, si vede e si lascia. */
export async function percorriConTab(pagina: Page): Promise<void> {
  const attesi = await pagina.evaluate(() => {
    const candidati = [
      ...document.querySelectorAll<HTMLElement>(
        "a[href], button:enabled, input:enabled, select:enabled, textarea:enabled, summary, [tabindex='0']",
      ),
    ].filter((nodo) => nodo.checkVisibility());
    // Di un gruppo di scelte Tab raggiunge solo quella attiva
    const raggiungibili = candidati.filter(
      (n) => !(n instanceof HTMLInputElement && n.type === "radio" && !n.checked),
    );
    raggiungibili.forEach((nodo, i) => {
      nodo.dataset.prova = String(i);
    });
    (document.activeElement as HTMLElement | null)?.blur();
    return raggiungibili.map((nodo) => nodo.outerHTML.slice(0, 120));
  });
  const visti = new Set<string>();
  // Un campo data ha più fermate: giorno, mese, anno e calendario
  const passiMassimi = attesi.length + 5 + 4 * attesi.filter((n) => /type="date"/.test(n)).length;
  for (let passi = 0; passi < passiMassimi && visti.size < attesi.length; passi += 1) {
    await pagina.keyboard.press(tab(pagina));
    await fuocoVisibile(pagina);
    const quale = await pagina.evaluate(
      () => (document.activeElement as HTMLElement | null)?.dataset.prova,
    );
    if (quale) visti.add(quale);
  }
  const saltati = attesi.filter((_, i) => !visti.has(String(i)));
  expect(saltati, `non raggiunti con Tab su ${pagina.url()}`).toEqual([]);
}

export async function creaUtente(api: APIRequestContext, email = nuovaEmail()): Promise<string> {
  const corpo = { email, password: PASSWORD };
  const registrazione = await api.post("/api/account/registrazione", {
    data: { ...corpo, accetta_termini: true },
  });
  expect(registrazione.status(), await registrazione.text()).toBe(201);
  await accedi(api, corpo);
  return email;
}

export async function accedi(
  api: APIRequestContext,
  credenziali: { email: string; password: string },
): Promise<void> {
  const accesso = await api.post("/api/account/accesso", { data: credenziali });
  expect(accesso.status(), await accesso.text()).toBe(200);
}

/**
 * WCAG 2.1.1: ogni riquadro che può scorrere in orizzontale riceve il fuoco, o contiene qualcosa che
 * lo riceve. axe lo segnala solo se il riquadro scorre in quel momento, e questo dipende dai
 * caratteri del sistema e dai dati.
 */
export async function scorrevoliDaTastiera(pagina: Page): Promise<void> {
  const esclusi = await pagina.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>("body *")]
      .filter((elemento) => /auto|scroll/.test(getComputedStyle(elemento).overflowX))
      .filter(
        (elemento) =>
          ![elemento, ...elemento.querySelectorAll<HTMLElement>("*")].some((e) => e.tabIndex >= 0),
      )
      .map((elemento) => elemento.outerHTML.slice(0, 160)),
  );
  expect(esclusi, `riquadri che la tastiera non fa scorrere su ${pagina.url()}`).toEqual([]);
}
