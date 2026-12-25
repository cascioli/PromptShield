"""Modello del giudice scelto dall'amministratore"""

import sqlalchemy as sa
from alembic import op

revision = "t16_modello_giudice"
down_revision = "t17_recupero"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("impostazioni_sistema", sa.Column("modello_giudice", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("impostazioni_sistema", "modello_giudice")
