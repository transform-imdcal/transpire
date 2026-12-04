"""Ideas record the currency their financial estimate was entered in.

Revision ID: 20261203_0039
Revises: 20261201_0038
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261203_0039"
down_revision: str | None = "20261201_0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ideas",
        sa.Column("financial_currency", sa.String(3), nullable=False, server_default="INR"),
    )


def downgrade() -> None:
    op.drop_column("ideas", "financial_currency")
