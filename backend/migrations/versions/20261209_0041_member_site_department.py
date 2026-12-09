"""Each person's site and department, from HR or their profile.

Revision ID: 20261209_0041
Revises: 20261208_0040
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0041"
down_revision: str | None = "20261208_0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for column in ("site_id", "department_id"):
        op.add_column(
            "memberships",
            sa.Column(
                column,
                sa.UUID(as_uuid=True),
                sa.ForeignKey("configuration_items.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
    # Where the values came from: "hr" (the HR file) or "self" (the person's profile).
    op.add_column(
        "memberships",
        sa.Column("org_source", sa.String(16), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("memberships", "org_source")
    op.drop_column("memberships", "department_id")
    op.drop_column("memberships", "site_id")
