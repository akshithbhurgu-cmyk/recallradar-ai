"""Create the non-superuser application role required for meaningful RLS.

Revision ID: 20261007_0003
Revises: 20261007_0002
Create Date: 2026-10-07
"""

from alembic import op

revision = "20261007_0003"
down_revision = "20261007_0002"
branch_labels = None
depends_on = None

APPLICATION_ROLE = "recall_radar_app"
LOCAL_APPLICATION_PASSWORD = "recall-radar-app-local-password"


def upgrade() -> None:
    # Local-only role provisioning. Production deployment provisions the same
    # least-privilege role through managed-secret infrastructure before running
    # migrations; the application must never use the migration owner account.
    op.execute(
        f"""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APPLICATION_ROLE}') THEN
            CREATE ROLE {APPLICATION_ROLE}
              LOGIN PASSWORD '{LOCAL_APPLICATION_PASSWORD}'
              NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
          ELSE
            ALTER ROLE {APPLICATION_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
          END IF;
        END $$;
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APPLICATION_ROLE}")
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APPLICATION_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APPLICATION_ROLE}"
    )


def downgrade() -> None:
    op.execute(f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {APPLICATION_ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {APPLICATION_ROLE}")
