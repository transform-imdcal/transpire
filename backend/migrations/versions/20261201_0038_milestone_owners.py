"""Milestones can have several owners.

Revision ID: 20261201_0038
Revises: 20261127_0037
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision: str = "20261201_0038"
down_revision: str | None = "20261127_0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_milestones",
        sa.Column(
            "owner_user_ids",
            ARRAY(UUID(as_uuid=True)),
            nullable=False,
            server_default=sa.text("'{}'::uuid[]"),
        ),
    )
    # Existing milestones keep their one owner as the first (and only) owner.
    op.execute(
        "UPDATE project_milestones SET owner_user_ids = ARRAY[owner_user_id] "
        "WHERE owner_user_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("project_milestones", "owner_user_ids")
