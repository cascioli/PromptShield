import { useEffect, useState } from "react";
import { richiesta } from "../../api/richiesta";
import { useTitolo } from "../../componenti/useTitolo";
import { type Contatto, TitolareContatto, type VistaContatto } from "./TitolareContatto";

export function Informativa() {
  useTitolo("Informativa sulla privacy");
  const [vista, setVista] = useState<VistaContatto>({ fase: "attesa" });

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
    <article className="testo-legale">
      <h1>Informativa sulla privacy</h1>
      <p>
        Questa pagina spiega quali dati usiamo su PromptShield, perché li usiamo e quali diritti
        hai. Il GDPR è il regolamento europeo sulla protezione dei dati personali.
      </p>

      <TitolareContatto vista={vista} />

      <h2>Dati raccolti</h2>
      <ul>
        <li>
          Email e password. La password non viene mai salvata così com'è: resta solo il suo hash,
          cioè un'impronta che non permette di risalire alla password.
        </li>
        <li>La data e ora in cui accetti i termini d'uso e l'informativa.</li>
        <li>
          Un cookie di sessione, cioè un piccolo file che il browser conserva per tenerti connesso.
          È un cookie tecnico: non usiamo cookie di profilazione, cioè quelli che servono a creare
          profili su di te.
        </li>
        <li>
          Le configurazioni dei chatbot che inserisci: intestazioni (informazioni inviate con ogni
          richiesta al chatbot), system prompt (le istruzioni con cui il chatbot è configurato) e
          canary (valori finti che inserisci per vedere se il chatbot li rivela). Sono cifrati nella
          base dati, cioè nell'archivio della piattaforma.
        </li>
        <li>
          I messaggi inviati e le risposte ricevute durante le campagne, cioè le serie di messaggi
          di prova.
        </li>
        <li>
          Un registro degli accessi e delle azioni rilevanti, per esempio la creazione di un chatbot
          o l'avvio di una campagna.
        </li>
      </ul>

      <h2>Finalità e base giuridica</h2>
      <p>
        La base giuridica è il motivo previsto dalla legge che rende lecito usare i dati. Usiamo i
        dati per due scopi:
      </p>
      <ul>
        <li>
          creare e gestire il tuo account e fornirti il servizio. Base giuridica: art. 6, par. 1,
          lettera b) del GDPR, cioè l'esecuzione di un contratto.
        </li>
        <li>
          la sicurezza: il registro degli accessi e il blocco dell'account dopo tentativi di accesso
          errati. Base giuridica: art. 6, par. 1, lettera f) del GDPR, cioè il legittimo interesse.
        </li>
      </ul>

      <h2>Destinatari</h2>
      <p>
        Nessun servizio esterno riceve i tuoi dati. Tutto resta nella piattaforma e nel programma
        che esegue i modelli linguistici su questo computer.
      </p>
      <p>L'unico traffico in uscita di una campagna va al chatbot scelto dall'utente.</p>

      <h2>Conservazione</h2>
      <p>
        L'account e le configurazioni dei chatbot restano finché non li elimini o non ne chiedi la
        cancellazione. Le campagne vengono cancellate automaticamente dopo {testoDurata(vista)}.
      </p>
      <p>
        Se chiedi la cancellazione dei tuoi dati, la eseguiamo entro 30 giorni dalla richiesta,
        backup compresi.
      </p>
      <p>
        Puoi eliminare il tuo account dalla pagina Il tuo account: l'eliminazione rimuove subito
        chatbot, campagne e report.
      </p>
      <p>
        Il registro degli accessi e delle azioni non ha una scadenza. Quando elimini l'account le
        sue voci restano, ma senza il tuo nome e senza dettagli: riportano solo l'azione, la data e
        l'ora.
      </p>

      <h2>Conferimento dei dati</h2>
      <p>
        Email e password sono obbligatori: senza di essi non puoi avere un account. Lo scopo del
        chatbot, il system prompt e i canary sono facoltativi.
      </p>

      <h2>Processo decisionale automatizzato</h2>
      <p>
        Nessun processo decisionale automatizzato e nessuna profilazione (art. 22 GDPR).
        Profilazione significa usare i dati per valutare aspetti della persona.
      </p>

      <h2>Trasferimenti fuori dall'UE</h2>
      <p>
        Nessun trasferimento di dati fuori dall'Unione europea da parte della piattaforma. Se il
        chatbot che scegli è ospitato in un paese extra UE, i messaggi di prova arrivano anche lì.
      </p>

      <h2>I tuoi diritti</h2>
      <p>Gli artt. 15-21 del GDPR ti danno questi diritti:</p>
      <ul>
        <li>accesso: sapere quali dati abbiamo su di te;</li>
        <li>rettifica: correggere i dati sbagliati;</li>
        <li>cancellazione: chiedere che i dati vengano eliminati;</li>
        <li>limitazione: chiedere di sospendere l'uso dei dati;</li>
        <li>portabilità: ricevere i dati in un formato leggibile da un computer;</li>
        <li>opposizione: opporti all'uso dei dati basato sul legittimo interesse.</li>
      </ul>
      <p>Per esercitarli scrivi al contatto indicato nella sezione Titolare e contatto.</p>

      <h2>Reclamo al Garante</h2>
      <p>
        Se ritieni che i tuoi dati siano usati in modo non corretto, puoi fare un reclamo al Garante
        per la protezione dei dati personali.
      </p>
    </article>
  );
}

/** Senza risposta dell'API vale la durata iniziale, che l'amministratore può aver cambiato. */
function testoDurata(vista: VistaContatto): string {
  if (vista.fase !== "pronto") {
    return "90 giorni, salvo una durata diversa scelta dall'amministratore";
  }
  const giorni = vista.contatto.giorni_conservazione;
  return giorni === 1 ? "1 giorno" : `${giorni} giorni`;
}
