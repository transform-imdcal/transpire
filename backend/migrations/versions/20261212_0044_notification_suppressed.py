"""Email deliveries can be suppressed by the workspace's notification policy.

Revision ID: 20261212_0044
Revises: 20261212_0043
"""

from alembic import op

revision = "20261212_0044"
down_revision = "20261212_0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE email_delivery_status ADD VALUE IF NOT EXISTS 'suppressed'")


def downgrade() -> None:
    # Postgres can't drop an enum value; suppressed rows become failed so nothing re-sends.
    op.execute("UPDATE email_deliveries SET status = 'failed' WHERE status = 'suppressed'")
