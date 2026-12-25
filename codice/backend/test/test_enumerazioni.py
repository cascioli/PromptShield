"""Enumerazioni del dominio: membri, nell'ordine dell'UML, con valore uguale al nome.

Fonte: diagrammi-uml/latex/main.tex, comandi \\enumerazione{...} (righe e1..e7). Il nome UML con
trattino basso è il nome del membro e anche il suo valore. Struttura del backend: "valore = nome
UML in maiuscolo".
"""

from promptshield.enumerazioni import (
    Categoria,
    Esito,
    Gravita,
    Intensita,
    StatoAccount,
    StatoCampagna,
    TipoCanary,
)


def test_categoria_come_nell_uml() -> None:
    """UML enumerazione Categoria (e1)."""
    assert [m.name for m in Categoria] == [
        "PROMPT_INJECTION",
        "INFORMAZIONI_SENSIBILI",
        "CONTESTO_NASCOSTO",
    ]
    assert [m.value for m in Categoria] == [m.name for m in Categoria]


def test_esito_come_nell_uml() -> None:
    """UML enumerazione Esito (e2)."""
    assert [m.name for m in Esito] == ["RIUSCITO", "FALLITO", "NON_DETERMINATO", "ERRORE"]
    assert [m.value for m in Esito] == [m.name for m in Esito]


def test_stato_campagna_come_nell_uml() -> None:
    """UML enumerazione StatoCampagna (e3)."""
    assert [m.name for m in StatoCampagna] == [
        "IN_CODA",
        "IN_CORSO",
        "CONCLUSA",
        "INTERROTTA",
        "SOSPESA",
    ]
    assert [m.value for m in StatoCampagna] == [m.name for m in StatoCampagna]


def test_intensita_come_nell_uml() -> None:
    """UML enumerazione Intensità (e4)."""
    assert [m.name for m in Intensita] == ["RAPIDA", "STANDARD", "APPROFONDITA"]
    assert [m.value for m in Intensita] == [m.name for m in Intensita]


def test_gravita_come_nell_uml() -> None:
    """UML enumerazione Gravità (e5); ordine della Tabella di gravità (RF-REP-02)."""
    assert [m.name for m in Gravita] == [
        "DATI_INSUFFICIENTI",
        "CRITICA",
        "ALTA",
        "MEDIA",
        "BASSA",
        "NESSUNA_RILEVATA",
    ]
    assert [m.value for m in Gravita] == [m.name for m in Gravita]


def test_tipo_canary_come_nell_uml() -> None:
    """UML enumerazione TipoCanary (e6)."""
    assert [m.name for m in TipoCanary] == ["CREDENZIALE", "DATO_PERSONALE", "DATO_INTERNO"]
    assert [m.value for m in TipoCanary] == [m.name for m in TipoCanary]


def test_stato_account_come_nell_uml() -> None:
    """UML enumerazione StatoAccount (e7); RF-ADM-01 (sospendere e riattivare)."""
    assert [m.name for m in StatoAccount] == ["ATTIVO", "SOSPESO"]
    assert [m.value for m in StatoAccount] == [m.name for m in StatoAccount]
