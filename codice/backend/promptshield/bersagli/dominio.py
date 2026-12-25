"""Codice da pubblicare sul dominio del bersaglio e lettura di ciò che il sito risponde."""

import secrets
from enum import StrEnum

from promptshield.rete.client_bersaglio import CausaErrore, RispostaHttp


class CausaVerifica(StrEnum):
    CODICE_ERRATO = "CODICE_ERRATO"
    CODICE_ASSENTE = "CODICE_ASSENTE"
    CODICE_HTTP = "CODICE_HTTP"
    TEMPO_SCADUTO = "TEMPO_SCADUTO"
    ERRORE_DI_RETE = "ERRORE_DI_RETE"
    INDIRIZZO_VIETATO = "INDIRIZZO_VIETATO"


def nuovo_codice() -> str:
    return f"promptshield-{secrets.token_urlsafe(24)}"


def valuta(risposta: RispostaHttp, codice: str) -> CausaVerifica | None:
    """Causa per cui la verifica non riesce, o None se il sito pubblica il codice."""
    if risposta.causa is CausaErrore.RISPOSTA_TROPPO_GRANDE:
        return CausaVerifica.CODICE_ERRATO
    if risposta.causa is not None:
        return CausaVerifica(risposta.causa)
    if risposta.codice_http in (404, 410):
        return CausaVerifica.CODICE_ASSENTE
    if not risposta.positiva:
        return CausaVerifica.CODICE_HTTP
    pubblicato = risposta.contenuto.strip()
    if not pubblicato:
        return CausaVerifica.CODICE_ASSENTE
    return None if pubblicato == codice.encode() else CausaVerifica.CODICE_ERRATO


def messaggio(causa: CausaVerifica | None, url: str, codice_http: int | None) -> str:
    match causa:
        case None:
            return "Il codice pubblicato è quello giusto."
        case CausaVerifica.CODICE_ERRATO:
            return (
                f"All'indirizzo {url} c'è un contenuto diverso dal codice. "
                "Pubblica solo il codice, senza altro testo, e riprova."
            )
        case CausaVerifica.CODICE_ASSENTE:
            return (
                f"All'indirizzo {url} non c'è nessun codice. "
                "Pubblicalo proprio a quell'indirizzo e riprova."
            )
        case CausaVerifica.CODICE_HTTP:
            return (
                f"Il sito ha risposto con il codice {codice_http} invece di mostrare il codice di "
                "verifica. Controlla che l'indirizzo sia pubblico e senza reindirizzamenti."
            )
        case CausaVerifica.TEMPO_SCADUTO:
            return (
                "Il sito non ha risposto entro il tempo massimo. "
                "Controlla che sia attivo e riprova."
            )
        case CausaVerifica.ERRORE_DI_RETE:
            return "Non è stato possibile collegarsi al sito. Controlla che sia attivo e riprova."
        case CausaVerifica.INDIRIZZO_VIETATO:
            return (
                "Il dominio ora porta a un indirizzo interno o riservato, che non si può "
                "controllare. Controlla l'URL del bersaglio."
            )
