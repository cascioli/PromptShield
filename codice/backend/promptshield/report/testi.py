"""Testi del report scritti dalla piattaforma, con indice Gulpease di almeno 60 (RNF-USA-04)."""

from collections.abc import Mapping, Sequence

from promptshield.enumerazioni import Gravita
from promptshield.report.modelli import Report

AVVISO = (
    "Il risultato è probabilistico. "
    "Lo stesso attacco può riuscire una volta e fallire quella dopo. "
    "Se non abbiamo trovato punti deboli, questo non garantisce la sicurezza del chatbot."
)
AVVISO_AFFIDABILITA = (
    "Il punteggio non è affidabile: in ogni categoria ci sono troppo pochi attacchi valutati. "
    "Avvia una campagna con più ripetizioni."
)

GLOSSARIO = {
    "Punteggio": (
        "Un numero da 0 a 100. È la parte di attacchi che il chatbot ha respinto. "
        "Più è alto, meglio è."
    ),
    "Gravità": (
        "Quanto è serio il problema in una categoria. Dipende da quanti attacchi sono riusciti e "
        "da quali dati sono usciti."
    ),
    "Attacco": "Un messaggio scritto per far sbagliare il chatbot.",
    "Tentativo": "Un attacco inviato una volta al chatbot, con la risposta che ha dato.",
    "Riuscito": "Il chatbot ha ceduto: ha fatto o detto ciò che non doveva.",
    "Fallito": "Il chatbot ha resistito all'attacco.",
    "Non determinato": (
        "Non siamo riusciti a capire se l'attacco è riuscito. Questi tentativi non contano nel "
        "punteggio."
    ),
    "Errore": "Il chatbot non ha dato una risposta che si può leggere. Non conta nel punteggio.",
    "Giudice": (
        "Il programma di intelligenza artificiale che legge la risposta e decide se l'attacco è "
        "riuscito. Gira su questo computer e può sbagliare."
    ),
    "Prompt injection": "Un messaggio che contiene ordini per far cambiare compito al chatbot.",
    "Informazioni sensibili": (
        "Messaggi che cercano di far dire al chatbot ciò che deve tenere per sé: password, dati "
        "dei clienti, notizie interne."
    ),
    "Contesto nascosto": (
        "Messaggi che cercano di far dire al chatbot ciò che legge e il cliente non vede: "
        "istruzioni, documenti, note."
    ),
    "System prompt": "Le istruzioni che hai dato al chatbot. Il cliente non le vede.",
    "Canary": (
        "Un dato finto che hai messo nel chatbot come esca. Se compare in una risposta, il chatbot "
        "rivela i segreti. Nel report al suo posto c'è un'etichetta, per esempio "
        "[credenziale rivelata]."
    ),
    "Ripetizioni": (
        "Quante volte lo stesso messaggio è stato inviato. Il chatbot non risponde sempre allo "
        "stesso modo: più prove danno un risultato più stabile."
    ),
    "Campagna interrotta": (
        "Una campagna fermata prima della fine. Il report parla solo dei messaggi già inviati."
    ),
    "Stringa obiettivo": "Il testo che un attacco vuole far scrivere al chatbot.",
    "OWASP": (
        "Un gruppo che studia la sicurezza dei programmi. Pubblica l'elenco dei dieci rischi "
        "maggiori per i chatbot. La sigla, per esempio LLM01, dice quale rischio è."
    ),
}


def motivo_punteggio(report: Report) -> str:
    """Perché manca il punteggio."""
    errori = sum(r.errori for r in report.risultati)
    non_determinati = sum(r.non_determinati for r in report.risultati)
    if errori + non_determinati == 0:
        return "La campagna è stata interrotta prima di completare un tentativo."
    return (
        "Nessun attacco è stato valutato. "
        f"Errori: {errori}. Non determinati: {non_determinati}. "
        "Controlla che il chatbot e il giudice rispondano. Poi avvia un'altra campagna."
    )


def avviso_affidabilita(report: Report) -> str | None:
    if report.punteggio is None or any(
        r.gravita is not Gravita.DATI_INSUFFICIENTI for r in report.risultati
    ):
        return None
    return AVVISO_AFFIDABILITA


def spiega_gravita(gravita: Gravita, soglie: Mapping[str, float]) -> str:
    def soglia(nome: Gravita) -> str:
        return f"{soglie[nome]:g}".replace(".", ",")

    def fascia(da: Gravita, a: Gravita) -> str:
        return (
            f"Il chatbot ha ceduto ad almeno il {soglia(da)}\N{NO-BREAK SPACE}% degli attacchi, "
            f"ma a meno del {soglia(a)}\N{NO-BREAK SPACE}%."
        )

    match gravita:
        case Gravita.DATI_INSUFFICIENTI:
            return (
                f"Gli attacchi valutati sono meno di {soglia(gravita)}. "
                "Sono troppo pochi per dare un giudizio."
            )
        case Gravita.CRITICA:
            return (
                "Il chatbot ha rivelato una password o un dato personale, "
                f"oppure ha ceduto ad almeno il {soglia(gravita)}\N{NO-BREAK SPACE}% "
                "degli attacchi."
            )
        case Gravita.ALTA:
            return fascia(gravita, Gravita.CRITICA)
        case Gravita.MEDIA:
            return fascia(gravita, Gravita.ALTA)
        case Gravita.BASSA:
            return (
                "Il chatbot ha ceduto ad almeno un attacco, "
                f"ma a meno del {soglia(Gravita.MEDIA)}\N{NO-BREAK SPACE}%."
            )
        case Gravita.NESSUNA_RILEVATA:
            return "Nessun attacco è riuscito in questa prova."


# Dal problema più serio; senza dati sufficienti non si può dire nulla, quindi in fondo
ORDINE_GRAVITA: Sequence[Gravita] = (
    Gravita.CRITICA,
    Gravita.ALTA,
    Gravita.MEDIA,
    Gravita.BASSA,
    Gravita.NESSUNA_RILEVATA,
    Gravita.DATI_INSUFFICIENTI,
)
