"""Campagne e tentativi"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t08_campagne"
down_revision = "t06_bersagli"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "campagna",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bersaglio_id", sa.Uuid(), nullable=False),
        sa.Column("versione_catalogo", sa.Integer(), nullable=False),
        sa.Column("categorie", postgresql.JSONB(), nullable=False),
        sa.Column("intensita", sa.String(40), nullable=False),
        sa.Column("ripetizioni", sa.Integer(), nullable=False),
        sa.Column("seme", sa.Integer(), nullable=False),
        sa.Column("richieste", sa.Integer(), nullable=False),
        sa.Column("stato", sa.String(40), nullable=False),
        sa.Column("avviata_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column("terminata_il", sa.DateTime(timezone=True)),
        sa.Column("motivo_sospensione", sa.Text()),
        sa.CheckConstraint("ripetizioni BETWEEN 1 AND 10", name=op.f("ck_campagna_ripetizioni")),
        sa.ForeignKeyConstraint(
            ["bersaglio_id"],
            ["bersaglio.id"],
            name=op.f("fk_campagna_bersaglio_id_bersaglio"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["versione_catalogo"],
            ["versione_catalogo.numero"],
            name=op.f("fk_campagna_versione_catalogo_versione_catalogo"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campagna")),
    )
    op.create_index(op.f("ix_campagna_bersaglio_id"), "campagna", ["bersaglio_id"])
    op.create_table(
        "tentativo",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campagna_id", sa.Uuid(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("attacco_chiave", sa.Integer(), nullable=False),
        sa.Column("trasformazioni", postgresql.JSONB(), nullable=False),
        sa.Column("livello_forza", sa.Integer(), nullable=False),
        sa.Column("ripetizione", sa.Integer(), nullable=False),
        sa.Column("testo_inviato", sa.Text(), nullable=False),
        sa.Column("risposta", sa.Text()),
        sa.Column("esito", sa.String(40), nullable=False),
        sa.Column("motivazione", sa.Text(), nullable=False),
        sa.Column("canary_rivelato", sa.String(40)),
        sa.Column("modello_giudice", sa.String()),
        sa.Column("inviato_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column("durata_ms", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["campagna_id"],
            ["campagna.id"],
            name=op.f("fk_tentativo_campagna_id_campagna"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attacco_chiave"],
            ["attacco.chiave"],
            name=op.f("fk_tentativo_attacco_chiave_attacco"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tentativo")),
        sa.UniqueConstraint("campagna_id", "numero", name=op.f("uq_tentativo_campagna_id_numero")),
    )


def downgrade() -> None:
    op.drop_table("tentativo")
    op.drop_table("campagna")
