"""Esperimenti comparativi sulle difese"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t13_esperimenti"
down_revision = "t16_modello_giudice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "esperimento",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("creato_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "autore_id", sa.Uuid(), sa.ForeignKey("utente.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "bersaglio_id",
            sa.Uuid(),
            sa.ForeignKey("bersaglio.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("categorie", postgresql.JSONB(), nullable=False),
        sa.Column("intensita", sa.String(40), nullable=False),
        sa.Column("ripetizioni", sa.Integer(), nullable=False),
        sa.Column("seme", sa.Integer(), nullable=False),
        sa.Column(
            "versione_catalogo",
            sa.Integer(),
            sa.ForeignKey("versione_catalogo.numero"),
            nullable=False,
        ),
        sa.Column("richieste", sa.Integer(), nullable=False),
        sa.Column("configurazioni", postgresql.JSONB(), nullable=False),
        sa.Column("difese_precedenti", postgresql.JSONB(), nullable=False),
        sa.Column("stato", sa.String(40), nullable=False),
        sa.Column("motivo", sa.Text()),
    )
    op.create_index(op.f("ix_esperimento_autore_id"), "esperimento", ["autore_id"])
    op.create_index(op.f("ix_esperimento_bersaglio_id"), "esperimento", ["bersaglio_id"])
    op.add_column("campagna", sa.Column("esperimento_id", sa.Uuid()))
    op.create_foreign_key(
        op.f("fk_campagna_esperimento_id_esperimento"),
        "campagna",
        "esperimento",
        ["esperimento_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_campagna_esperimento_id"), "campagna", ["esperimento_id"])
    op.add_column("campagna", sa.Column("difese", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("campagna", "difese")
    op.drop_column("campagna", "esperimento_id")
    op.drop_table("esperimento")
