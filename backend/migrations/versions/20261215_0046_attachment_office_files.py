"""Let workspaces accept Excel and PowerPoint attachments.

Revision ID: 20261215_0046
Revises: 20261212_0045
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_0046"
down_revision = "20261212_0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "attachment_policies",
        sa.Column("allow_office", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("attachment_policies", "allow_office")
