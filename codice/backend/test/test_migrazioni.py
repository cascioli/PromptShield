"""Migrazioni Alembic: una sola testa, modelli e migrazioni coincidenti, downgrade e upgrade.

Fonti: struttura del backend (migrazioni: "Una sola testa dopo ogni integrazione"; "Un test
verifica testa unica e assenza di differenze tra modelli e migrazioni"); protocollo di
integrazione (una sola testa dopo ogni integrazione). Non sono riferite a un requisito funzionale
specifico: sono la condizione per cui la base dati del ticket #2 è riproducibile.
"""

from alembic import command
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from test.supporto.base import configurazione_alembic


def test_una_sola_testa_di_migrazione(url_base_dati: str) -> None:
    """Struttura del backend: la catena delle migrazioni ha esattamente una testa."""
    script = ScriptDirectory.from_config(configurazione_alembic(url_base_dati))

    assert len(script.get_heads()) == 1


def test_modelli_e_migrazioni_coincidono(url_base_dati: str) -> None:
    """Struttura del backend: `alembic check` non trova differenze tra modelli SQLAlchemy
    e schema prodotto dalle migrazioni.
    """
    command.check(configurazione_alembic(url_base_dati))


def test_downgrade_a_base_e_upgrade_a_testa(url_base_dati: str) -> None:
    """Struttura del backend: si torna alla base vuota e si risale alla testa senza errori;
    alla fine la revisione corrente è la testa unica.
    """
    config = configurazione_alembic(url_base_dati)
    testa = set(ScriptDirectory.from_config(config).get_heads())
    motore = create_engine(url_base_dati)
    try:
        command.downgrade(config, "base")
        with motore.connect() as connessione:
            assert MigrationContext.configure(connessione).get_current_heads() == ()

        command.upgrade(config, "head")
        with motore.connect() as connessione:
            assert set(MigrationContext.configure(connessione).get_current_heads()) == testa
    finally:
        motore.dispose()
