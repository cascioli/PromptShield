from alembic import context
from sqlalchemy import NullPool, create_engine

from promptshield.basedati import Base
from promptshield.configurazione import leggi_configurazione
from promptshield.moduli import importa_dai_moduli

importa_dai_moduli("modelli")

url = context.config.get_main_option("sqlalchemy.url") or leggi_configurazione().database_url

with create_engine(url, poolclass=NullPool).connect() as connessione:
    context.configure(
        connection=connessione, target_metadata=Base.metadata, compare_server_default=True
    )
    with context.begin_transaction():
        context.run_migrations()
