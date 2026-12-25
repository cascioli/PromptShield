"""Esito automatico conservato alla prima correzione"""

import sqlalchemy as sa
from alembic import op

revision = "t15_correzione"
down_revision = "t10_report"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tentativo", sa.Column("esito_originale", sa.String(40)))


def downgrade() -> None:
    op.drop_column("tentativo", "esito_originale")
