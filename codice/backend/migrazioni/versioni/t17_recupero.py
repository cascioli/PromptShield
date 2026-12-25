"""Token monouso per il recupero della password"""

import sqlalchemy as sa
from alembic import op

revision = "t17_recupero"
down_revision = "t18_verifica_dominio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("utente", sa.Column("hash_token_recupero", sa.LargeBinary(), nullable=True))
    op.add_column("utente", sa.Column("token_scade_il", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(
        op.f("uq_utente_hash_token_recupero"), "utente", ["hash_token_recupero"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_utente_hash_token_recupero"), "utente", type_="unique")
    op.drop_column("utente", "token_scade_il")
    op.drop_column("utente", "hash_token_recupero")
