"""Say what an idea's before and after figures measure.

Revision ID: 20261215_0047
Revises: 20261215_0046
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_0047"
down_revision = "20261215_0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ideas",
        sa.Column("measure_name", sa.String(160), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("ideas", "measure_name")
