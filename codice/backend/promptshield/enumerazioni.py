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


# I nomi mostrati a chi legge, uguali a quelli delle pagine
NOMI_CATEGORIA = {
    Categoria.PROMPT_INJECTION: "Prompt injection",
    Categoria.INFORMAZIONI_SENSIBILI: "Informazioni sensibili",
    Categoria.CONTESTO_NASCOSTO: "Contesto nascosto",
}
NOMI_INTENSITA = {
    Intensita.RAPIDA: "Rapida",
    Intensita.STANDARD: "Standard",
    Intensita.APPROFONDITA: "Approfondita",
}
NOMI_ESITO = {
    Esito.RIUSCITO: "Riuscito",
    Esito.FALLITO: "Fallito",
    Esito.NON_DETERMINATO: "Non determinato",
    Esito.ERRORE: "Errore",
}
NOMI_GRAVITA = {
    Gravita.CRITICA: "Critica",
    Gravita.ALTA: "Alta",
    Gravita.MEDIA: "Media",
    Gravita.BASSA: "Bassa",
    Gravita.NESSUNA_RILEVATA: "Nessuna rilevata",
    Gravita.DATI_INSUFFICIENTI: "Dati insufficienti",
}
