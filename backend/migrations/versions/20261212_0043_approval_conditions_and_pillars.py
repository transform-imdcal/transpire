"""Approval workflow conditions, per-idea routes, task origins and SQDCP pillar categories.

- workflow_versions.flow: the steps' order with Yes/No condition blocks (empty = linear).
- ideas.approval_route: the steps an idea goes through, chosen when it was submitted.
- idea_approval_stages.origin: route / delegated / added / returned / reopened.
- Categories record their SQDCP pillar; existing ones (the URS catalogue) are Cost, and every
  workspace gets starter categories for Safety, Quality, Delivery and People.

Revision ID: 20261212_0043
Revises: 20261210_0042
Create Date: 2026-12-12
"""

import json
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.domains.configuration.pillar_categories import PILLAR_CATEGORIES

revision: str = "20261212_0043"
down_revision: str | None = "20261210_0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _code(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")[:80]


def upgrade() -> None:
    op.add_column(
        "workflow_versions",
        sa.Column("flow", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column("ideas", sa.Column("approval_route", JSONB(), nullable=True))
    op.add_column(
        "idea_approval_stages",
        sa.Column("origin", sa.String(16), nullable=False, server_default="route"),
    )
    bind = op.get_bind()
    # Tasks created by delegation before this column existed.
    bind.execute(
        sa.text(
            "UPDATE idea_approval_stages SET origin = 'delegated' "
            "WHERE resolution_note LIKE 'Delegated by %'"
        )
    )
    # Every category so far belongs to the Cost pillar.
    bind.execute(
        sa.text(
            'UPDATE configuration_items SET metadata = metadata || \'{"pillar": "cost"}\'::jsonb '
            "WHERE kind = 'category' AND NOT (metadata ? 'pillar')"
        )
    )
    base = bind.execute(
        sa.text(
            "SELECT tenant_id, coalesce(max(sort_order), -1) + 1 FROM configuration_items "
            "WHERE kind = 'category' GROUP BY tenant_id"
        )
    ).all()
    offsets = {tenant_id: offset for tenant_id, offset in base}
    tenants = [row[0] for row in bind.execute(sa.text("SELECT id FROM tenants")).all()]
    for tenant_id in tenants:
        offset = offsets.get(tenant_id, 0)
        for index, category in enumerate(PILLAR_CATEGORIES):
            code = _code(str(category["name"]))
            bind.execute(
                sa.text(
                    "INSERT INTO configuration_items "
                    "(id, tenant_id, kind, code, name, is_active, sort_order, metadata) "
                    "VALUES (gen_random_uuid(), :tenant_id, 'category', :code, :name, true, "
                    ":sort_order, CAST(:metadata AS jsonb)) "
                    "ON CONFLICT (tenant_id, kind, code) DO NOTHING"
                ),
                {
                    "tenant_id": tenant_id,
                    "code": code,
                    "name": category["name"],
                    "sort_order": offset + index,
                    "metadata": json.dumps(
                        {"applies": "Both", "pillar": category["pillar"], "source": "URS"}
                    ),
                },
            )
            parent_id = bind.scalar(
                sa.text(
                    "SELECT id FROM configuration_items "
                    "WHERE tenant_id = :tenant_id AND kind = 'category' AND code = :code"
                ),
                {"tenant_id": tenant_id, "code": code},
            )
            subs = category["subs"]
            assert isinstance(subs, list)
            for sub_index, sub in enumerate(subs):
                bind.execute(
                    sa.text(
                        "INSERT INTO configuration_items "
                        "(id, tenant_id, kind, code, name, parent_id, is_active, sort_order, "
                        "metadata) VALUES (gen_random_uuid(), :tenant_id, 'subcategory', :code, "
                        ":name, :parent_id, true, :sort_order, CAST(:metadata AS jsonb)) "
                        "ON CONFLICT (tenant_id, kind, code) DO NOTHING"
                    ),
                    {
                        "tenant_id": tenant_id,
                        "code": f"{code}_{_code(sub['name'])}"[:80],
                        "name": sub["name"],
                        "parent_id": parent_id,
                        "sort_order": sub_index,
                        "metadata": json.dumps(
                            {
                                "title_template": sub["titleTemplate"],
                                "problem": sub["problem"],
                                "business_case": sub["solution"],
                                "kpi": sub["kpi"],
                                "area": sub["area"],
                                "source": "URS",
                            }
                        ),
                    },
                )


def downgrade() -> None:
    op.drop_column("idea_approval_stages", "origin")
    op.drop_column("ideas", "approval_route")
    op.drop_column("workflow_versions", "flow")
    # Pillar categories stay: ideas may already use them.
