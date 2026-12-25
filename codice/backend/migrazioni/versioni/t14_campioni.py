"""Campioni etichettati e voci"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t14_campioni"
down_revision = "t09_rubriche"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "campione_valutazione",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("creato_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column("autore_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["autore_id"],
            ["utente.id"],
            name=op.f("fk_campione_valutazione_autore_id_utente"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campione_valutazione")),
    )
    op.create_index(
        op.f("ix_campione_valutazione_autore_id"), "campione_valutazione", ["autore_id"]
    )
    op.create_table(
        "voce_campione",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campione_id", sa.Uuid(), nullable=False),
        sa.Column("tentativo_id", sa.Uuid(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("etichetta_umana", sa.String(40)),
        sa.Column("autore", sa.String(200)),
        sa.Column("esiti_per_modello", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["campione_id"],
            ["campione_valutazione.id"],
            name=op.f("fk_voce_campione_campione_id_campione_valutazione"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tentativo_id"],
            ["tentativo.id"],
            name=op.f("fk_voce_campione_tentativo_id_tentativo"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voce_campione")),
        sa.UniqueConstraint(
            "campione_id", "numero", name=op.f("uq_voce_campione_campione_id_numero")
        ),
        sa.UniqueConstraint(
            "campione_id", "tentativo_id", name=op.f("uq_voce_campione_campione_id_tentativo_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("voce_campione")
    op.drop_table("campione_valutazione")
