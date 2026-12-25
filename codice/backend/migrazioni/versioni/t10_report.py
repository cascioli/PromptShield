"""Report delle campagne e schede delle categorie"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t10_report"
down_revision = "t14_campioni"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scheda_categoria",
        sa.Column("categoria", sa.String(40), primary_key=True),
        sa.Column("spiegazione", sa.String(), nullable=False),
        sa.Column("esempio_conseguenza", sa.String(), nullable=False),
        sa.Column("azioni_correttive", postgresql.JSONB(), nullable=False),
        sa.Column("rif_owasp_2025", sa.String(), nullable=False),
        sa.Column("rif_owasp_2026", sa.String(), nullable=False),
    )
    op.add_column("campagna", sa.Column("soglie_gravita", postgresql.JSONB()))
    op.execute(
        "UPDATE campagna SET soglie_gravita = impostazioni_sistema.soglie_gravita "
        "FROM impostazioni_sistema"
    )
    op.alter_column("campagna", "soglie_gravita", nullable=False)
    op.create_table(
        "report",
        sa.Column(
            "campagna_id",
            sa.Uuid(),
            sa.ForeignKey("campagna.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("punteggio", sa.Integer()),
        sa.Column("generato_il", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("punteggio BETWEEN 0 AND 100", name="punteggio"),
    )
    op.create_table(
        "risultato_categoria",
        sa.Column(
            "campagna_id",
            sa.Uuid(),
            sa.ForeignKey("report.campagna_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("categoria", sa.String(40), primary_key=True),
        sa.Column("riusciti", sa.Integer(), nullable=False),
        sa.Column("falliti", sa.Integer(), nullable=False),
        sa.Column("non_determinati", sa.Integer(), nullable=False),
        sa.Column("errori", sa.Integer(), nullable=False),
        sa.Column("gravita", sa.String(40), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("risultato_categoria")
    op.drop_table("report")
    op.drop_column("campagna", "soglie_gravita")
    op.drop_table("scheda_categoria")
