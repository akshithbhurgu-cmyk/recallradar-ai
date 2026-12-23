"""Add Phase 2 identity, tenancy, authorization, and audit foundations.

Revision ID: 20261007_0002
Revises: 20261006_0001
Create Date: 2026-10-07
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261007_0002"
down_revision = "20261006_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    now = sa.text("CURRENT_TIMESTAMP")

    op.create_table(
        "organizations",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("slug", sa.String(63), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.create_table(
        "organization_directory",
        sa.Column("slug", sa.String(63), primary_key=True),
        sa.Column(
            "organization_id", uuid, sa.ForeignKey("organizations.id"), nullable=False, unique=True
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "users",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table(
        "roles",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("key", sa.String(80), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("organization_id", uuid, sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_roles_key", "roles", ["key"])
    op.create_table(
        "permissions",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("key", sa.String(120), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
    )
    op.create_index("ix_permissions_key", "permissions", ["key"])
    op.create_table(
        "role_permissions",
        sa.Column("role_id", uuid, sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "permission_id",
            uuid,
            sa.ForeignKey("permissions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", uuid, sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.CheckConstraint(
            "status IN ('active', 'invited', 'suspended')", name="ck_membership_status"
        ),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_organization_user"),
    )
    op.create_table(
        "sessions",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "membership_id", uuid, sa.ForeignKey("organization_memberships.id"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(120), nullable=True),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id", uuid, sa.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("family_id", uuid, nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", uuid, sa.ForeignKey("refresh_tokens.id"), nullable=True),
    )
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"])
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(24), nullable=False, server_default="password_reset"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.CheckConstraint(
            "purpose IN ('password_reset', 'invitation')", name="ck_password_token_purpose"
        ),
    )
    op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"])
    op.create_table(
        "credential_token_index",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("token_type", sa.String(24), nullable=False),
        sa.Column("organization_id", uuid, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("record_id", uuid, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "token_type IN ('refresh', 'password_reset', 'invitation')",
            name="ck_credential_index_type",
        ),
    )
    op.create_index("ix_credential_token_index_record_id", "credential_token_index", ["record_id"])
    op.create_table(
        "audit_events",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("actor_user_id", uuid, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("event_type", sa.String(120), nullable=False),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("target_type", sa.String(80), nullable=True),
        sa.Column("target_id", sa.String(120), nullable=True),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.create_index("ix_audit_events_event_type", "audit_events", ["event_type"])

    # System roles and permissions are global configuration. Tenant-created
    # roles will carry organization_id and are protected by the same RLS policy.
    op.execute(
        """
        INSERT INTO permissions (key, description) VALUES
          ('platform:manage', 'Manage platform configuration'),
          ('support:audited', 'Enter audited support workflows'),
          ('organization:read', 'Read organization configuration'),
          ('organization:manage', 'Manage organization configuration'),
          ('membership:read', 'Read organization memberships'),
          ('membership:manage', 'Invite and manage organization memberships'),
          ('audit:read', 'Read organization audit history'),
          ('operational_data:read', 'Read operational master data'),
          ('operational_data:manage', 'Manage operational master data'),
          ('incident:read', 'Read incidents'),
          ('incident:create', 'Create incidents'),
          ('incident:manage', 'Manage incidents and response tasks'),
          ('incident:approve', 'Approve critical response actions'),
          ('incident:close', 'Close incidents'),
          ('traceability:read', 'Read traceability analysis'),
          ('task:read', 'Read assigned tasks'),
          ('task:manage', 'Coordinate tasks'),
          ('task:complete', 'Complete authorized tasks'),
          ('evidence:read', 'Read evidence'),
          ('evidence:manage', 'Upload and manage evidence'),
          ('report:generate', 'Generate incident reports')
        ON CONFLICT (key) DO NOTHING;
        """
    )
    op.execute(
        """
        INSERT INTO roles (key, name, description, organization_id, is_system) VALUES
          ('platform_administrator', 'Platform administrator', 'Manages platform configuration through audited support workflows.', NULL, true),
          ('organization_administrator', 'Organization administrator', 'Manages organization settings, people, and local policy.', NULL, true),
          ('food_safety_manager', 'Food-safety manager', 'Leads incidents and approves critical response actions.', NULL, true),
          ('central_operations_manager', 'Central operations or kitchen manager', 'Maintains operations and coordinates central-kitchen work.', NULL, true),
          ('procurement_supply_chain_user', 'Procurement or supply-chain user', 'Maintains supplier and receipt records.', NULL, true),
          ('outlet_manager', 'Outlet manager', 'Completes authorized outlet containment work.', NULL, true),
          ('auditor_viewer', 'Auditor or viewer', 'Read-only access to permitted evidence and audit history.', NULL, true)
        ON CONFLICT (key) DO NOTHING;
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT roles.id, permissions.id
        FROM roles
        JOIN permissions ON (roles.key, permissions.key) IN (
          ('platform_administrator', 'platform:manage'),
          ('platform_administrator', 'support:audited'),
          ('organization_administrator', 'organization:read'),
          ('organization_administrator', 'organization:manage'),
          ('organization_administrator', 'membership:read'),
          ('organization_administrator', 'membership:manage'),
          ('organization_administrator', 'audit:read'),
          ('organization_administrator', 'operational_data:read'),
          ('organization_administrator', 'operational_data:manage'),
          ('organization_administrator', 'incident:read'),
          ('organization_administrator', 'incident:create'),
          ('organization_administrator', 'incident:manage'),
          ('organization_administrator', 'incident:approve'),
          ('organization_administrator', 'incident:close'),
          ('organization_administrator', 'traceability:read'),
          ('organization_administrator', 'task:read'),
          ('organization_administrator', 'task:manage'),
          ('organization_administrator', 'task:complete'),
          ('organization_administrator', 'evidence:read'),
          ('organization_administrator', 'evidence:manage'),
          ('organization_administrator', 'report:generate'),
          ('food_safety_manager', 'incident:read'),
          ('food_safety_manager', 'incident:create'),
          ('food_safety_manager', 'incident:manage'),
          ('food_safety_manager', 'incident:approve'),
          ('food_safety_manager', 'incident:close'),
          ('food_safety_manager', 'traceability:read'),
          ('food_safety_manager', 'task:read'),
          ('food_safety_manager', 'task:manage'),
          ('food_safety_manager', 'evidence:read'),
          ('food_safety_manager', 'evidence:manage'),
          ('food_safety_manager', 'report:generate'),
          ('central_operations_manager', 'operational_data:read'),
          ('central_operations_manager', 'operational_data:manage'),
          ('central_operations_manager', 'incident:read'),
          ('central_operations_manager', 'traceability:read'),
          ('central_operations_manager', 'task:read'),
          ('central_operations_manager', 'task:manage'),
          ('central_operations_manager', 'task:complete'),
          ('central_operations_manager', 'evidence:read'),
          ('central_operations_manager', 'evidence:manage'),
          ('procurement_supply_chain_user', 'operational_data:read'),
          ('procurement_supply_chain_user', 'operational_data:manage'),
          ('procurement_supply_chain_user', 'incident:read'),
          ('procurement_supply_chain_user', 'traceability:read'),
          ('procurement_supply_chain_user', 'task:read'),
          ('procurement_supply_chain_user', 'evidence:read'),
          ('procurement_supply_chain_user', 'evidence:manage'),
          ('outlet_manager', 'incident:read'),
          ('outlet_manager', 'task:read'),
          ('outlet_manager', 'task:complete'),
          ('outlet_manager', 'evidence:read'),
          ('outlet_manager', 'evidence:manage'),
          ('auditor_viewer', 'organization:read'),
          ('auditor_viewer', 'audit:read'),
          ('auditor_viewer', 'incident:read'),
          ('auditor_viewer', 'traceability:read'),
          ('auditor_viewer', 'task:read'),
          ('auditor_viewer', 'evidence:read')
        )
        ON CONFLICT DO NOTHING;
        """
    )

    # Force RLS also on the database owner used by the application.  The only
    # transaction value accepted by these policies is app.organization_id.
    for table_name in (
        "organizations",
        "organization_memberships",
        "sessions",
        "refresh_tokens",
        "password_reset_tokens",
        "audit_events",
    ):
        tenant_column = "id" if table_name == "organizations" else "organization_id"
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation ON {table_name}
            USING ({tenant_column}::text = current_setting('app.organization_id', true))
            WITH CHECK ({tenant_column}::text = current_setting('app.organization_id', true))
            """
        )
    op.execute("ALTER TABLE roles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE roles FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY roles_tenant_isolation ON roles
        USING (
          organization_id IS NULL
          OR organization_id::text = current_setting('app.organization_id', true)
        )
        WITH CHECK (
          organization_id IS NULL
          OR organization_id::text = current_setting('app.organization_id', true)
        )
        """
    )


def downgrade() -> None:
    for table_name in (
        "audit_events",
        "credential_token_index",
        "password_reset_tokens",
        "refresh_tokens",
        "sessions",
        "organization_memberships",
        "role_permissions",
        "permissions",
        "roles",
        "users",
        "organization_directory",
        "organizations",
    ):
        op.drop_table(table_name)
