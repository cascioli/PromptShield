"""Verifica del controllo del dominio di un bersaglio"""

import sqlalchemy as sa
from alembic import op

revision = "t18_verifica_dominio"
down_revision = "t06_bersagli"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verifica_dominio",
        sa.Column("bersaglio_id", sa.Uuid(), nullable=False),
        sa.Column("dominio", sa.Text(), nullable=False),
        sa.Column("codice", sa.Text(), nullable=False),
        sa.Column("verificata_il", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["bersaglio_id"],
            ["bersaglio.id"],
            name=op.f("fk_verifica_dominio_bersaglio_id_bersaglio"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("bersaglio_id", name=op.f("pk_verifica_dominio")),
    )


def downgrade() -> None:
    op.drop_table("verifica_dominio")
