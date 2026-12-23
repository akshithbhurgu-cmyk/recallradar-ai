"""Enable foundation database extensions.

Revision ID: 20261006_0001
Revises:
Create Date: 2026-10-06
"""

from alembic import op

revision = "20261006_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")


def downgrade() -> None:
    # Extensions may be shared by later migrations; retain them on downgrade.
    pass
