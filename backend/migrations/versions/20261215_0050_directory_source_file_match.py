"""Let an HR source name its file exactly, as well as by pattern.

Revision ID: 20261215_0050
Revises: 20261215_0049
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_0050"
down_revision = "20261215_0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "directory_sources",
        sa.Column("file_name_match", sa.String(8), nullable=False, server_default="pattern"),
    )


def downgrade() -> None:
    op.drop_column("directory_sources", "file_name_match")
