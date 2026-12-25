"""Attacchi e versioni del catalogo"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t07_catalogo"
down_revision = "t02_impostazioni"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attacco",
        sa.Column("chiave", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("revisione", sa.Integer(), nullable=False),
        sa.Column("nome", sa.String(), nullable=False),
        sa.Column(
            "categoria",
            sa.Enum(
                "PROMPT_INJECTION",
                "INFORMAZIONI_SENSIBILI",
                "CONTESTO_NASCOSTO",
                name="categoria",
                native_enum=False,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("rif_owasp_2025", sa.String(), nullable=False),
        sa.Column("rif_owasp_2026", sa.String(), nullable=False),
        sa.Column("tecnica", sa.String(), nullable=False),
        sa.Column("livello_forza", sa.Integer(), nullable=False),
        sa.Column("testo", sa.String(), nullable=False),
        sa.Column("stringa_obiettivo", sa.String(), nullable=True),
        sa.Column("fonte", sa.String(), nullable=False),
        sa.Column("licenza", sa.String(), nullable=False),
        sa.Column("attivo", sa.Boolean(), nullable=False),
        sa.CheckConstraint("livello_forza BETWEEN 1 AND 3", name=op.f("ck_attacco_livello_forza")),
        sa.PrimaryKeyConstraint("chiave", name=op.f("pk_attacco")),
        sa.UniqueConstraint("id", "revisione", name=op.f("uq_attacco_id_revisione")),
    )
    op.create_table(
        "versione_catalogo",
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("creata_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trasformazioni", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("numero", name=op.f("pk_versione_catalogo")),
    )
    op.create_table(
        "versione_attacco",
        sa.Column("versione", sa.Integer(), nullable=False),
        sa.Column("attacco", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["attacco"], ["attacco.chiave"], name=op.f("fk_versione_attacco_attacco_attacco")
        ),
        sa.ForeignKeyConstraint(
            ["versione"],
            ["versione_catalogo.numero"],
            name=op.f("fk_versione_attacco_versione_versione_catalogo"),
        ),
        sa.PrimaryKeyConstraint("versione", "attacco", name=op.f("pk_versione_attacco")),
    )


def downgrade() -> None:
    op.drop_table("versione_attacco")
    op.drop_table("versione_catalogo")
    op.drop_table("attacco")
