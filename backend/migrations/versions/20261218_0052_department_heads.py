"""Department heads kept by admins, per site, country or group; a country on each site.

Revision ID: 20261218_0052
Revises: 20261215_0051
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261218_0052"
down_revision = "20261215_0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("configuration_items", sa.Column("country", sa.String(80), nullable=True))
    op.create_table(
        "department_head_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "department_id",
            UUID(as_uuid=True),
            sa.ForeignKey("configuration_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column(
            "site_id",
            UUID(as_uuid=True),
            sa.ForeignKey("configuration_items.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("country", sa.String(80), nullable=True),
        sa.Column("scope_key", sa.String(120), nullable=False),
        sa.Column(
            "membership_id",
            UUID(as_uuid=True),
            sa.ForeignKey("memberships.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("attention", sa.String(24), nullable=False, server_default=""),
        sa.Column("attention_note", sa.String(400), nullable=False, server_default=""),
        sa.Column("acknowledged", sa.String(24), nullable=False, server_default=""),
        sa.Column(
            "updated_by_user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "department_id", "scope_key", name="uq_department_head_rules_scope"
        ),
        sa.CheckConstraint(
            "(scope = 'site' AND site_id IS NOT NULL AND country IS NULL)"
            " OR (scope = 'country' AND country IS NOT NULL AND site_id IS NULL)"
            " OR (scope = 'group' AND site_id IS NULL AND country IS NULL)",
            name="ck_department_head_rules_scope",
        ),
    )
    op.create_index(
        "ix_department_head_rules_tenant_department",
        "department_head_rules",
        ["tenant_id", "department_id"],
    )
    # Tenant isolation, as for every tenant-owned table.
    op.execute("ALTER TABLE department_head_rules ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE department_head_rules FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY department_head_rules_tenant_isolation ON department_head_rules
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.drop_table("department_head_rules")
    op.drop_column("configuration_items", "country")
