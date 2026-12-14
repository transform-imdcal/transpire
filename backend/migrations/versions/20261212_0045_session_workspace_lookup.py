"""Let the public pages find the workspace of an existing sign-in session.

Revision ID: 20261212_0045
Revises: 20261212_0044
"""

from alembic import op

revision = "20261212_0045"
down_revision = "20261212_0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION resolve_session_workspace(p_token_hash text)
        RETURNS TABLE (membership_id uuid, tenant_id uuid, slug varchar, name varchar)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT memberships.id, tenants.id, tenants.slug, tenants.name
            FROM auth_sessions
            JOIN memberships
              ON memberships.user_id = auth_sessions.user_id
             AND memberships.tenant_id = auth_sessions.tenant_id
            JOIN tenants ON tenants.id = auth_sessions.tenant_id
            WHERE auth_sessions.token_hash = p_token_hash
              AND auth_sessions.revoked_at IS NULL
              AND auth_sessions.expires_at > now()
              AND memberships.status = 'active'
              AND tenants.status = 'active'
            LIMIT 1
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS resolve_session_workspace(text)")
