"""Let a site take several HR locations, by name or pattern.

Revision ID: 20261215_0051
Revises: 20261215_0050
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261215_0051"
down_revision = "20261215_0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "configuration_items",
        sa.Column("hr_names", JSONB, nullable=False, server_default="[]"),
    )
    # A site made from the HR directory keeps the HR text it was made from.
    op.execute(
        """
        UPDATE configuration_items
           SET hr_names = jsonb_build_array(metadata->>'hr_name')
         WHERE kind = 'site' AND coalesce(metadata->>'hr_name', '') <> ''
        """
    )


def downgrade() -> None:
    op.drop_column("configuration_items", "hr_names")
