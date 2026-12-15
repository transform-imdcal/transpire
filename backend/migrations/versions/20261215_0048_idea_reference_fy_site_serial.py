"""Idea references become IDEA-FY<AABB>-<SITE>-<serial>.

Sites get a short reference code (filled from their names here, editable in Admin › Sites), and
a counter per site and financial year hands out serials. Existing ideas keep their references.

Revision ID: 20261215_0048
Revises: 20261215_0047
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "20261215_0048"
down_revision = "20261215_0047"
branch_labels = None
depends_on = None


def _default_short_code(name: str, taken: set[str]) -> str:
    # Same rule as app.domains.ideas.reference.default_short_code, frozen for this migration.
    words = re.findall(r"[A-Za-z0-9]+", name.upper())
    base = "".join(word[0] for word in words)[:4] if len(words) >= 2 else (words or [""])[0][:3]
    if len(base) < 2:
        base = (base + "SITE")[:3]
    code, n = base, 2
    while code in taken:
        suffix = str(n)
        code, n = base[: 6 - len(suffix)] + suffix, n + 1
    taken.add(code)
    return code


def upgrade() -> None:
    op.add_column("configuration_items", sa.Column("short_code", sa.String(6), nullable=True))
    op.create_index(
        "uq_configuration_items_tenant_kind_short_code",
        "configuration_items",
        ["tenant_id", "kind", "short_code"],
        unique=True,
        postgresql_where=sa.text("short_code IS NOT NULL"),
    )

    connection = op.get_bind()
    sites = connection.execute(
        sa.text(
            "SELECT id, tenant_id, name FROM configuration_items "
            "WHERE kind = 'site' ORDER BY tenant_id, is_active DESC, created_at, name"
        )
    ).all()
    taken: dict[object, set[str]] = {}
    for site_id, tenant_id, name in sites:
        code = _default_short_code(name, taken.setdefault(tenant_id, set()))
        connection.execute(
            sa.text("UPDATE configuration_items SET short_code = :code WHERE id = :id"),
            {"code": code, "id": site_id},
        )

    op.create_table(
        "idea_reference_counters",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("financial_year", sa.String(4), nullable=False),
        sa.Column("site_code", sa.String(8), nullable=False),
        sa.Column("last_serial", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "tenant_id", "financial_year", "site_code", name="uq_idea_reference_counters_scope"
        ),
    )
    op.create_index(
        "ix_idea_reference_counters_tenant_id", "idea_reference_counters", ["tenant_id"]
    )
    op.execute("ALTER TABLE idea_reference_counters ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE idea_reference_counters FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY idea_reference_counters_tenant_isolation ON idea_reference_counters
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.drop_table("idea_reference_counters")
    op.drop_index("uq_configuration_items_tenant_kind_short_code", table_name="configuration_items")
    op.drop_column("configuration_items", "short_code")
