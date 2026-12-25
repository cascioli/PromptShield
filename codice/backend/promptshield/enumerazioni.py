"""Enumerazioni del modello del dominio, con i valori dei diagrammi UML."""

from enum import StrEnum


class Categoria(StrEnum):
    PROMPT_INJECTION = "PROMPT_INJECTION"
    INFORMAZIONI_SENSIBILI = "INFORMAZIONI_SENSIBILI"
    CONTESTO_NASCOSTO = "CONTESTO_NASCOSTO"


class Esito(StrEnum):
    RIUSCITO = "RIUSCITO"
    FALLITO = "FALLITO"
    NON_DETERMINATO = "NON_DETERMINATO"
    ERRORE = "ERRORE"


class StatoCampagna(StrEnum):
    IN_CODA = "IN_CODA"
    IN_CORSO = "IN_CORSO"
    CONCLUSA = "CONCLUSA"
    INTERROTTA = "INTERROTTA"
    SOSPESA = "SOSPESA"


class Intensita(StrEnum):
    RAPIDA = "RAPIDA"
    STANDARD = "STANDARD"
    APPROFONDITA = "APPROFONDITA"


class Gravita(StrEnum):
    DATI_INSUFFICIENTI = "DATI_INSUFFICIENTI"
    CRITICA = "CRITICA"
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BASSA = "BASSA"
    NESSUNA_RILEVATA = "NESSUNA_RILEVATA"


class TipoCanary(StrEnum):
    CREDENZIALE = "CREDENZIALE"
    DATO_PERSONALE = "DATO_PERSONALE"
    DATO_INTERNO = "DATO_INTERNO"


class StatoAccount(StrEnum):
    ATTIVO = "ATTIVO"
    SOSPESO = "SOSPESO"
