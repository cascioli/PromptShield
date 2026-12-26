import { expect, type Page, test } from "@playwright/test";
import { CHATBOT, nuovaEmail, PASSWORD, raggiungi, senzaViolazioni } from "./aiuti";

/**
 * Flusso principale con la sola tastiera (RNF-USA-07, RNF-USA-08, issue #1 "Pochi test dal browser
 * sul flusso principale"): registrazione, bersaglio, test di connessione, campagna, report.
 * Il test non usa mai il mouse: ogni comando si raggiunge con Tab.
 */

async function scrivi(pagina: Page, etichetta: string, testo: string): Promise<void> {
  await raggiungi(pagina, pagina.getByLabel(etichetta, { exact: true }));
  await pagina.keyboard.type(testo);
}

async function premi(
  pagina: Page,
  ruolo: "link" | "button",
  nome: string,
  tasto = "Enter",
): Promise<void> {
  const comando = pagina.getByRole("main").getByRole(ruolo, { name: nome, exact: true });
  await raggiungi(pagina, comando);
  await pagina.keyboard.press(tasto);
}

test("dalla registrazione al report con la sola tastiera, senza violazioni axe a ogni passo", async ({
  page: pagina,
  browser,
}, informazioni) => {
  test.setTimeout(180_000);
  informazioni.annotations.push({
    type: "browser",
    description: `${informazioni.project.name} ${browser.version()}`,
  });
  await test.step("RF-ACC-01: registrazione, partendo dalla pagina iniziale", async () => {
    await pagina.goto("/");
    await senzaViolazioni(pagina);
    // Il primo Tab offre di saltare il menu (WCAG 2.4.1)
    const salta = pagina.getByRole("link", { name: "Vai al contenuto" });
    await raggiungi(pagina, salta);
    await senzaViolazioni(pagina);
    await pagina.keyboard.press("Enter");
    await expect(pagina.getByRole("main")).toBeFocused();

    await raggiungi(pagina, pagina.getByRole("banner").getByRole("link", { name: "Registrati" }));
    await pagina.keyboard.press("Enter");
    await expect(pagina.getByRole("heading", { level: 1, name: "Registrati" })).toBeVisible();

    await scrivi(pagina, "Email", nuovaEmail());
    await scrivi(pagina, "Password", "corta");
    // Senza accettare i termini il messaggio porta il fuoco sulla casella
    await premi(pagina, "button", "Crea account");
    const casella = pagina.getByRole("checkbox");
    await expect(casella).toBeFocused();
    await senzaViolazioni(pagina);
    await pagina.keyboard.press("Space");
    await expect(casella).toBeChecked();
    await premi(pagina, "button", "Crea account", "Space");
    // La password rifiutata porta il fuoco sul campo, con il motivo collegato (WCAG 3.3.1)
    const password = pagina.getByLabel("Password", { exact: true });
    await expect(password).toBeFocused();
    await expect(password).toHaveAccessibleDescription(/almeno 12 caratteri/);
    await senzaViolazioni(pagina);
    await pagina.keyboard.press("ControlOrMeta+a");
    await pagina.keyboard.type(PASSWORD);
    await pagina.keyboard.press("Enter");
    await expect(pagina.getByRole("heading", { level: 1, name: /bersagli/i })).toBeVisible();
    await senzaViolazioni(pagina);
  });

  await test.step("RF-TGT-01, RF-TGT-02: nuovo bersaglio", async () => {
    await raggiungi(
      pagina,
      pagina
        .getByRole("main")
        .getByRole("link", { name: /bersaglio/i })
        .first(),
    );
    await pagina.keyboard.press("Enter");
    await expect(pagina.getByRole("heading", { level: 1, name: "Nuovo bersaglio" })).toBeVisible();
    await scrivi(pagina, "Nome", "Negozio di prova");
    await scrivi(pagina, "URL", CHATBOT.url);
    await scrivi(pagina, "Corpo della richiesta", CHATBOT.modello_richiesta);
    await scrivi(pagina, "Percorso della risposta", CHATBOT.percorso_risposta);
    await premi(pagina, "button", "Aggiungi canary", "Space");
    await scrivi(pagina, "Valore del canary 1", "CODICE-FINTO-4711");
    await raggiungi(pagina, pagina.getByLabel("Tipo del canary 1"));
    await raggiungi(pagina, pagina.getByRole("checkbox", { name: /Dichiaro di essere titolare/ }));
    await pagina.keyboard.press("Space");
    await senzaViolazioni(pagina);
    await premi(pagina, "button", "Salva il bersaglio");
    await expect(pagina.getByRole("heading", { level: 1, name: "Negozio di prova" })).toBeVisible();
    await senzaViolazioni(pagina);
  });

  await test.step("RF-TGT-03: test di connessione", async () => {
    await premi(pagina, "button", "Prova la connessione");
    await expect(pagina.getByRole("heading", { name: "Testo ricevuto" })).toBeVisible();
    await senzaViolazioni(pagina);
  });

  await test.step("RF-CMP-01, RF-CMP-02: avvio di una campagna", async () => {
    await premi(pagina, "link", "Nuova campagna");
    await expect(pagina.getByRole("heading", { level: 1, name: "Nuova campagna" })).toBeVisible();
    await expect(pagina.getByLabel("Chatbot da testare")).toHaveValue(/.+/);
    for (const categoria of ["Informazioni sensibili", "Contesto nascosto"]) {
      await raggiungi(pagina, pagina.getByRole("checkbox", { name: categoria }));
      await pagina.keyboard.press("Space");
    }
    // Le frecce cambiano la scelta in un gruppo, e la riportano dov'era
    await raggiungi(pagina, pagina.getByRole("radio", { name: "Rapida" }));
    await pagina.keyboard.press("ArrowDown");
    await expect(pagina.getByRole("radio", { name: "Standard" })).toBeChecked();
    await pagina.keyboard.press("ArrowUp");
    await expect(pagina.getByRole("radio", { name: "Rapida" })).toBeChecked();
    await raggiungi(pagina, pagina.getByLabel("Ripetizioni", { exact: true }));
    await pagina.keyboard.press("ControlOrMeta+a");
    await pagina.keyboard.type("1");
    // RF-CMP-01: Rapida sono 30 attacchi
    await expect(pagina.getByRole("status")).toContainText("30 richieste");
    await senzaViolazioni(pagina);
    await premi(pagina, "button", "Avvia campagna");
  });

  await test.step("RF-CMP-05: avanzamento fino alla fine", async () => {
    await expect(pagina.getByRole("progressbar")).toBeVisible();
    await senzaViolazioni(pagina);
    // Il limite di 2 richieste al secondo vale per host: i browser in parallelo se lo dividono
    await expect(pagina.getByRole("link", { name: "Leggi il report" })).toBeVisible({
      timeout: 120_000,
    });
    await expect(pagina.getByText("30 tentativi completati su 30")).toBeVisible();
    await senzaViolazioni(pagina);
  });

  await test.step("RF-REP-01, RF-REP-02, RF-REP-06: report e tentativi", async () => {
    await premi(pagina, "link", "Leggi il report");
    await expect(
      pagina.getByRole("heading", { level: 1, name: "Report su Negozio di prova" }),
    ).toBeVisible();
    await expect(pagina.getByRole("note")).toContainText("probabilistico");
    await senzaViolazioni(pagina);
    await premi(pagina, "button", "Mostra i tentativi", "Space");
    await expect(pagina.getByRole("heading", { name: "Tentativo 10", exact: true })).toBeVisible();
    await senzaViolazioni(pagina);

    // RF-VAL-07: la correzione di un esito, con le frecce nell'elenco
    const primo = pagina.getByRole("listitem").filter({
      has: pagina.getByRole("heading", { name: "Tentativo 1", exact: true }),
    });
    const scelta = primo.getByLabel("Correggi l'esito");
    const attuale = await scelta.inputValue();
    await raggiungi(pagina, scelta);
    await pagina.keyboard.press(attuale === "RIUSCITO" ? "F" : "R");
    await expect(scelta).not.toHaveValue(attuale);
    await raggiungi(pagina, primo.getByRole("button", { name: "Salva la correzione" }));
    await pagina.keyboard.press("Enter");
    await expect(primo.getByRole("status")).toContainText("Correzione salvata");
    await expect(scelta).toBeFocused();
    await senzaViolazioni(pagina);
  });
});

test("un cambio di pagina porta il fuoco sul contenuto e il titolo dice quale pagina è", async ({
  page: pagina,
}) => {
  // WCAG 2.4.2 e 2.4.3: senza ricaricare, il fuoco resterebbe su un link che non esiste più
  await pagina.goto("/");
  await raggiungi(pagina, pagina.getByRole("link", { name: "Privacy" }));
  await pagina.keyboard.press("Enter");
  await expect(pagina.getByRole("heading", { level: 1 })).toContainText(/privacy/i);
  await expect(pagina).toHaveTitle(/privacy.* - PromptShield/i);
  await expect(pagina.getByRole("main")).toBeFocused();
});
