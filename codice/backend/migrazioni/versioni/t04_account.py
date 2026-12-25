"""Utenti, sessioni e registro di audit"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t04_account"
down_revision = "t02_impostazioni"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "utente",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("hash_password", sa.String(255), nullable=False),
        sa.Column(
            "stato",
            sa.Enum("ATTIVO", "SOSPESO", name="stato", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("ruolo", sa.String(20), nullable=False),
        sa.Column("termini_accettati_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "accessi_falliti_il",
            postgresql.ARRAY(sa.DateTime(timezone=True)),
            nullable=False,
        ),
        sa.Column("bloccato_fino", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_utente")),
        sa.UniqueConstraint("email", name=op.f("uq_utente_email")),
    )
    op.create_table(
        "sessione",
        sa.Column("hash_token", sa.LargeBinary(), nullable=False),
        sa.Column("utente_id", sa.Uuid(), nullable=False),
        sa.Column("creata_il", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ultima_attivita_il", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["utente_id"],
            ["utente.id"],
            name=op.f("fk_sessione_utente_id_utente"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("hash_token", name=op.f("pk_sessione")),
    )
    op.create_index(op.f("ix_sessione_utente_id"), "sessione", ["utente_id"])
    op.create_table(
        "voce_audit",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("istante", sa.DateTime(timezone=True), nullable=False),
        sa.Column("azione", sa.String(50), nullable=False),
        sa.Column("dettagli", sa.Text(), nullable=False),
        sa.Column("autore_id", sa.Uuid()),
        sa.ForeignKeyConstraint(
            ["autore_id"],
            ["utente.id"],
            name=op.f("fk_voce_audit_autore_id_utente"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voce_audit")),
    )
    op.create_index(op.f("ix_voce_audit_istante"), "voce_audit", ["istante"])
    op.create_index(op.f("ix_voce_audit_autore_id"), "voce_audit", ["autore_id"])


def downgrade() -> None:
    op.drop_table("voce_audit")
    op.drop_table("sessione")
    op.drop_table("utente")
