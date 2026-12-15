"""Let each HR source say which file names belong to it.

Revision ID: 20261215_0049
Revises: 20261215_0048
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_0049"
down_revision = "20261215_0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "directory_sources",
        sa.Column("file_name_pattern", sa.String(120), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("directory_sources", "file_name_pattern")
