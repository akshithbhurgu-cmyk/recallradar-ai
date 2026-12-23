"""Add deterministic Phase 4 traceability persistence.

Revision ID: 20261009_0005
Revises: 20261008_0004
Create Date: 2026-10-09
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261009_0005"
down_revision = "20261008_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    now = sa.text("CURRENT_TIMESTAMP")
    op.add_column("supplier_products", sa.Column("ingredient_id", uuid, nullable=True))
    op.create_foreign_key(
        "supplier_products_ingredient_id_fkey",
        "supplier_products",
        "ingredients",
        ["ingredient_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "impact_runs",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "initiated_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("query_json", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        sa.Column("snapshot_json", postgresql.JSONB(), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.create_table(
        "impact_nodes",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "impact_run_id",
            uuid,
            sa.ForeignKey("impact_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("node_type", sa.String(40), nullable=False),
        sa.Column("entity_id", uuid, nullable=False),
        sa.Column("classification", sa.String(24), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("path_json", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "impact_run_id", "node_type", "entity_id", name="uq_impact_node_entity"
        ),
    )
    op.create_table(
        "impact_edges",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "impact_run_id",
            uuid,
            sa.ForeignKey("impact_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "from_node_id",
            uuid,
            sa.ForeignKey("impact_nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "to_node_id", uuid, sa.ForeignKey("impact_nodes.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("edge_type", sa.String(64), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "impact_run_id", "from_node_id", "to_node_id", "edge_type", name="uq_impact_edge"
        ),
    )
    op.create_table(
        "impact_decisions",
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "impact_run_id",
            uuid,
            sa.ForeignKey("impact_runs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "decision_type", sa.String(40), nullable=False, server_default="analysis_snapshot"
        ),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("snapshot_json", postgresql.JSONB(), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    for table_name in ("impact_runs", "impact_nodes", "impact_edges", "impact_decisions"):
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation ON {table_name}
            USING (organization_id::text = current_setting('app.organization_id', true))
            WITH CHECK (organization_id::text = current_setting('app.organization_id', true))
            """
        )
    # Phase 5 introduces approval records. Until then every persisted
    # analysis decision is immutable from creation, which is stricter.
    op.execute(
        """
        CREATE FUNCTION prevent_impact_decision_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'impact decisions are immutable';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER impact_decisions_immutable
        BEFORE UPDATE OR DELETE ON impact_decisions
        FOR EACH ROW EXECUTE FUNCTION prevent_impact_decision_mutation();
        """
    )


def downgrade() -> None:
    op.drop_table("impact_decisions")
    op.execute("DROP FUNCTION prevent_impact_decision_mutation()")
    op.drop_table("impact_edges")
    op.drop_table("impact_nodes")
    op.drop_table("impact_runs")
    op.drop_constraint(
        "supplier_products_ingredient_id_fkey", "supplier_products", type_="foreignkey"
    )
    op.drop_column("supplier_products", "ingredient_id")
