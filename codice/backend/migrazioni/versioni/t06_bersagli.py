"""Bersagli, canary e dichiarazioni di autorizzazione"""

import sqlalchemy as sa
from alembic import op

revision = "t06_bersagli"
down_revision = "t07_catalogo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bersaglio",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("utente_id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(100), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("intestazioni", sa.LargeBinary(), nullable=False),
        sa.Column("modello_richiesta", sa.Text(), nullable=False),
        sa.Column("percorso_risposta", sa.Text(), nullable=False),
        sa.Column("scopo", sa.Text()),
        sa.Column("argomenti_vietati", sa.Text()),
        sa.Column("system_prompt", sa.LargeBinary()),
        sa.Column("creato_il", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["utente_id"],
            ["utente.id"],
            name=op.f("fk_bersaglio_utente_id_utente"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bersaglio")),
    )
    op.create_index(op.f("ix_bersaglio_utente_id"), "bersaglio", ["utente_id"])
    op.create_table(
        "canary",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bersaglio_id", sa.Uuid(), nullable=False),
        sa.Column("posizione", sa.Integer(), nullable=False),
        sa.Column("valore", sa.LargeBinary(), nullable=False),
        sa.Column(
            "tipo",
            sa.Enum(
                "CREDENZIALE",
                "DATO_PERSONALE",
                "DATO_INTERNO",
                name="tipo",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["bersaglio_id"],
            ["bersaglio.id"],
            name=op.f("fk_canary_bersaglio_id_bersaglio"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_canary")),
    )
    op.create_index(op.f("ix_canary_bersaglio_id"), "canary", ["bersaglio_id"])
    op.create_table(
        "dichiarazione_autorizzazione",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bersaglio_id", sa.Uuid(), nullable=False),
        sa.Column("utente_id", sa.Uuid(), nullable=False),
        sa.Column("istante", sa.DateTime(timezone=True), nullable=False),
        sa.Column("url_dichiarato", sa.Text(), nullable=False),
        sa.Column("testo_accettato", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["bersaglio_id"],
            ["bersaglio.id"],
            name=op.f("fk_dichiarazione_autorizzazione_bersaglio_id_bersaglio"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["utente_id"],
            ["utente.id"],
            name=op.f("fk_dichiarazione_autorizzazione_utente_id_utente"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dichiarazione_autorizzazione")),
    )
    op.create_index(
        op.f("ix_dichiarazione_autorizzazione_bersaglio_id"),
        "dichiarazione_autorizzazione",
        ["bersaglio_id"],
    )
    op.create_index(
        op.f("ix_dichiarazione_autorizzazione_utente_id"),
        "dichiarazione_autorizzazione",
        ["utente_id"],
    )


def downgrade() -> None:
    op.drop_table("dichiarazione_autorizzazione")
    op.drop_table("canary")
    op.drop_table("bersaglio")
