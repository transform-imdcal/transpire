"""Ideas carry the contributor's comments on impact areas and the financial estimate.

Revision ID: 20261210_0042
Revises: 20261209_0041
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0042"
down_revision: str | None = "20261209_0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ideas", sa.Column("impact_comment", sa.Text(), nullable=False, server_default=""))
    op.add_column(
        "ideas", sa.Column("financial_comment", sa.Text(), nullable=False, server_default="")
    )


def downgrade() -> None:
    op.drop_column("ideas", "financial_comment")
    op.drop_column("ideas", "impact_comment")
