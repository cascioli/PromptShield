"""Rubriche del giudice nella versione del catalogo"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t09_rubriche"
down_revision = "t18_verifica_dominio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Le versioni già salvate restano senza rubriche: il caricamento del catalogo ne crea una nuova
    op.add_column(
        "versione_catalogo",
        sa.Column("rubriche", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.alter_column("versione_catalogo", "rubriche", server_default=None)


def downgrade() -> None:
    op.drop_column("versione_catalogo", "rubriche")
