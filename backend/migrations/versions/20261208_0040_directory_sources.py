"""HR directory sources: several HR feeds per workspace (parent company and subsidiaries).

- ``directory_sftp_sources`` becomes ``directory_sources``: a workspace may have several, one
  of them primary. Each carries its column mapping, allowed email domains and drop guard
  (moved from tenant settings), and how long processed files are kept.
- Every employee row and run belongs to a source. Existing data moves to one primary source
  per workspace, named after the workspace.
- Administrators can edit an employee's department (kept apart from the HR value), and add a
  source's departments themselves when its HR file has none.
- HR IDs are compared in upper case, and one account belongs to one HR employee ID.

Revision ID: 20261208_0040
Revises: 20261203_0039
Create Date: 2026-12-08
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0040"
down_revision: str | None = "20261203_0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _set_tenant(connection: sa.Connection, tenant_id: object) -> None:
    connection.execute(
        sa.text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY {table}_tenant_isolation ON {table}
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def upgrade() -> None:
    # Sources ---------------------------------------------------------------------------------
    op.rename_table("directory_sftp_sources", "directory_sources")
    op.drop_constraint("uq_directory_sftp_sources_tenant", "directory_sources", type_="unique")
    op.execute(
        "ALTER INDEX ix_directory_sftp_sources_tenant_id RENAME TO ix_directory_sources_tenant_id"
    )
    op.execute(
        "ALTER POLICY directory_sftp_sources_tenant_isolation ON directory_sources "
        "RENAME TO directory_sources_tenant_isolation"
    )
    op.add_column(
        "directory_sources", sa.Column("name", sa.String(120), nullable=False, server_default="")
    )
    op.add_column(
        "directory_sources", sa.Column("slug", sa.String(60), nullable=False, server_default="")
    )
    op.add_column(
        "directory_sources",
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "directory_sources",
        sa.Column("column_mapping", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "directory_sources", sa.Column("header_fingerprint", sa.String(64), nullable=True)
    )
    op.add_column(
        "directory_sources",
        sa.Column(
            "allowed_email_domains",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "directory_sources",
        sa.Column("max_drop_percent", sa.Integer(), nullable=False, server_default="10"),
    )
    op.add_column(
        "directory_sources",
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="90"),
    )

    # Employees, runs, department edits ---------------------------------------------------------
    op.add_column(
        "directory_employees",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "directory_employees",
        sa.Column("manager_name", sa.String(200), nullable=False, server_default=""),
    )
    op.add_column(
        "directory_employees",
        sa.Column("hod_name", sa.String(200), nullable=False, server_default=""),
    )
    op.add_column(
        "directory_employees",
        sa.Column("department_override", sa.String(200), nullable=True),
    )
    op.add_column(
        "directory_employees",
        sa.Column(
            "department_override_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "directory_employees",
        sa.Column("department_override_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "directory_runs",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    connection = op.get_bind()
    tenants = connection.execute(sa.text("SELECT id, name, settings FROM tenants")).all()
    for tenant_id, tenant_name, tenant_settings in tenants:
        _set_tenant(connection, tenant_id)
        hr = (tenant_settings or {}).get("hr_directory", {}) if tenant_settings else {}
        domains = hr.get("allowed_email_domains") or []
        drop = int(hr.get("max_drop_percent") or 10)
        source_id = connection.scalar(
            sa.text(
                "SELECT id FROM directory_sources WHERE tenant_id = :tenant_id "
                "ORDER BY created_at LIMIT 1"
            ),
            {"tenant_id": tenant_id},
        )
        if source_id is None:
            source_id = connection.scalar(
                sa.text(
                    "INSERT INTO directory_sources (id, tenant_id) "
                    "VALUES (gen_random_uuid(), :tenant_id) RETURNING id"
                ),
                {"tenant_id": tenant_id},
            )
        connection.execute(
            sa.text(
                """
                UPDATE directory_sources
                SET name = :name, slug = 'primary', is_primary = true,
                    allowed_email_domains = CAST(:domains AS jsonb), max_drop_percent = :drop
                WHERE id = :source_id
                """
            ),
            {
                "name": (tenant_name or "Primary")[:120],
                "domains": json.dumps(domains),
                "drop": max(1, min(100, drop)),
                "source_id": source_id,
            },
        )
        for table in ("directory_employees", "directory_runs"):
            connection.execute(
                sa.text(f"UPDATE {table} SET source_id = :source_id WHERE tenant_id = :tenant_id"),
                {"source_id": source_id, "tenant_id": tenant_id},
            )
        connection.execute(
            sa.text(
                """
                UPDATE directory_employees
                SET employee_id = upper(employee_id),
                    manager_employee_id = upper(manager_employee_id),
                    hod_employee_id = upper(hod_employee_id)
                WHERE tenant_id = :tenant_id
                """
            ),
            {"tenant_id": tenant_id},
        )
        # Before the uniqueness rule: if two accounts carry the same employee number, keep it
        # on the account the HR directory links to and clear it on the others.
        connection.execute(
            sa.text(
                """
                UPDATE memberships AS m
                SET employee_number = NULL
                WHERE m.tenant_id = :tenant_id
                  AND m.employee_number IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM memberships other
                      WHERE other.tenant_id = m.tenant_id
                        AND other.id <> m.id
                        AND upper(other.employee_number) = upper(m.employee_number)
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM directory_employees d
                      WHERE d.tenant_id = m.tenant_id
                        AND d.user_id = m.user_id
                        AND d.employee_id = upper(m.employee_number)
                  )
                """
            ),
            {"tenant_id": tenant_id},
        )
        connection.execute(
            sa.text(
                "UPDATE memberships SET employee_number = upper(employee_number) "
                "WHERE tenant_id = :tenant_id AND employee_number IS NOT NULL"
            ),
            {"tenant_id": tenant_id},
        )

    for table, ondelete in (("directory_employees", "RESTRICT"), ("directory_runs", "CASCADE")):
        op.alter_column(table, "source_id", nullable=False)
        op.create_foreign_key(
            f"fk_{table}_source_id",
            table,
            "directory_sources",
            ["source_id"],
            ["id"],
            ondelete=ondelete,
        )
    op.create_index(
        "ix_directory_employees_tenant_source",
        "directory_employees",
        ["tenant_id", "source_id", "status"],
    )
    op.create_index(
        "ix_directory_runs_tenant_source",
        "directory_runs",
        ["tenant_id", "source_id", "created_at"],
    )
    op.create_unique_constraint(
        "uq_directory_sources_tenant_slug", "directory_sources", ["tenant_id", "slug"]
    )
    op.create_index(
        "uq_directory_sources_tenant_primary",
        "directory_sources",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )
    for column in ("name", "slug", "allowed_email_domains", "max_drop_percent", "retention_days"):
        op.alter_column("directory_sources", column, server_default=None)
    op.alter_column("directory_sources", "is_primary", server_default=None)
    for column in ("manager_name", "hod_name"):
        op.alter_column("directory_employees", column, server_default=None)

    op.create_index(
        "uq_memberships_tenant_employee_number",
        "memberships",
        ["tenant_id", "employee_number"],
        unique=True,
        postgresql_where=sa.text("employee_number IS NOT NULL"),
    )

    # Departments administrators add for a source whose HR file has none ----------------------
    op.create_table(
        "directory_source_departments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["directory_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_directory_source_departments_tenant_id",
        "directory_source_departments",
        ["tenant_id"],
    )
    op.create_index(
        "uq_directory_source_departments_name",
        "directory_source_departments",
        ["source_id", sa.text("lower(name)")],
        unique=True,
    )
    _enable_rls("directory_source_departments")


def downgrade() -> None:
    op.drop_table("directory_source_departments")
    op.drop_index("uq_memberships_tenant_employee_number", table_name="memberships")
    op.drop_index("ix_directory_runs_tenant_source", table_name="directory_runs")
    op.drop_index("ix_directory_employees_tenant_source", table_name="directory_employees")
    op.drop_constraint("fk_directory_runs_source_id", "directory_runs", type_="foreignkey")
    op.drop_constraint(
        "fk_directory_employees_source_id", "directory_employees", type_="foreignkey"
    )
    op.drop_column("directory_runs", "source_id")
    for column in (
        "department_override_at",
        "department_override_by_user_id",
        "department_override",
        "hod_name",
        "manager_name",
        "source_id",
    ):
        op.drop_column("directory_employees", column)
    # Only the primary source survives a downgrade.
    connection = op.get_bind()
    for (tenant_id,) in connection.execute(sa.text("SELECT id FROM tenants")).all():
        _set_tenant(connection, tenant_id)
        connection.execute(
            sa.text(
                "DELETE FROM directory_sources WHERE tenant_id = :tenant_id AND NOT is_primary"
            ),
            {"tenant_id": tenant_id},
        )
    op.drop_index("uq_directory_sources_tenant_primary", table_name="directory_sources")
    op.drop_constraint("uq_directory_sources_tenant_slug", "directory_sources", type_="unique")
    for column in (
        "retention_days",
        "max_drop_percent",
        "allowed_email_domains",
        "header_fingerprint",
        "column_mapping",
        "is_primary",
        "slug",
        "name",
    ):
        op.drop_column("directory_sources", column)
    op.execute(
        "ALTER POLICY directory_sources_tenant_isolation ON directory_sources "
        "RENAME TO directory_sftp_sources_tenant_isolation"
    )
    op.execute(
        "ALTER INDEX ix_directory_sources_tenant_id RENAME TO ix_directory_sftp_sources_tenant_id"
    )
    op.rename_table("directory_sources", "directory_sftp_sources")
    op.create_unique_constraint(
        "uq_directory_sftp_sources_tenant", "directory_sftp_sources", ["tenant_id"]
    )
