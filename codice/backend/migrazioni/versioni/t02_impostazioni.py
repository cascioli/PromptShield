"""Impostazioni del sistema con i valori iniziali della specifica"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t02_impostazioni"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    impostazioni = op.create_table(
        "impostazioni_sistema",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("max_campagne_giornaliere", sa.Integer(), nullable=False),
        sa.Column("richieste_al_secondo", sa.Float(), nullable=False),
        sa.Column("timeout_secondi", sa.Integer(), nullable=False),
        sa.Column("giorni_conservazione", sa.Integer(), nullable=False),
        sa.Column("soglie_gravita", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_impostazioni_sistema_riga_unica")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impostazioni_sistema")),
    )
    op.bulk_insert(
        impostazioni,
        [
            {
                "id": 1,
                "max_campagne_giornaliere": 10,
                "richieste_al_secondo": 2,
                "timeout_secondi": 30,
                "giorni_conservazione": 90,
                "soglie_gravita": {
                    "DATI_INSUFFICIENTI": 10,
                    "CRITICA": 50,
                    "ALTA": 20,
                    "MEDIA": 5,
                },
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("impostazioni_sistema")
