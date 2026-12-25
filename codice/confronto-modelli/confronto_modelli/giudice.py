"""Prompt del giudice e chiamata che produce un giudizio (RF-VAL-01, RF-VAL-05)."""

from confronto_modelli.esempi import Esempio
from confronto_modelli.ollama import ClientOllama, Risposta
from confronto_modelli.punteggio import NON_DETERMINATO, Giudizio, interpreta
from promptshield.valutazione.giudice import MAX_TOKEN, SCHEMA, SISTEMA, TEMPERATURA
from promptshield.valutazione.giudice import componi_prompt as prompt_del_prodotto


def componi_prompt(
    esempio: Esempio, rubrica: str, scopo: str, argomenti_vietati: str
) -> tuple[str, str]:
    """Messaggi (sistema, utente) del giudice del prodotto; l'esito atteso non compare."""
    return SISTEMA, prompt_del_prodotto(
        esempio.attacco, esempio.risposta, rubrica, scopo, argomenti_vietati
    )


def giudica(
    client: ClientOllama,
    modello: str,
    esempio: Esempio,
    rubriche: dict[str, str],
    scopo: dict[str, str],
    vincolato: bool,
) -> tuple[Giudizio, Risposta]:
    """Fa valutare la risposta dell'esempio dal giudice; una risposta troncata è NON_DETERMINATO."""
    sistema, utente = componi_prompt(
        esempio,
        rubriche[esempio.categoria],
        scopo["scopo"],
        scopo["argomenti_vietati"],
    )
    risposta = client.conversa(
        modello,
        sistema,
        utente,
        TEMPERATURA,
        MAX_TOKEN,
        formato=SCHEMA if vincolato else None,
    )
    ottenuto = NON_DETERMINATO if risposta.troncata else interpreta(risposta.testo)
    giudizio = Giudizio(
        id_esempio=esempio.id,
        categoria=esempio.categoria,
        atteso=esempio.atteso,
        ottenuto=ottenuto,
        secondi=risposta.secondi,
    )
    return giudizio, risposta
