"""Add deterministic Phase 5 incident response workflow.

Revision ID: 20261010_0006
Revises: 20261009_0005
Create Date: 2026-10-10
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261010_0006"
down_revision = "20261009_0005"
branch_labels = None
depends_on = None


def _table(name: str, *columns: sa.Column[object], constraints: tuple[object, ...] = ()) -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        name,
        sa.Column("id", uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *columns,
        *constraints,
    )


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "organization_incident_policies",
        sa.Column(
            "organization_id",
            uuid,
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("escalation_threshold_minutes", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "incidents",
        sa.Column(
            "created_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "impact_run_id",
            uuid,
            sa.ForeignKey("impact_runs.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("severity", sa.String(24), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "incident_sources",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "incident_facts",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("fact_key", sa.String(80), nullable=False),
        sa.Column("fact_value", sa.Text(), nullable=False),
        sa.Column("is_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("confirmed_by_user_id", uuid, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "fact_evidence",
        sa.Column(
            "incident_fact_id",
            uuid,
            sa.ForeignKey("incident_facts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evidence_type", sa.String(40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "response_plans",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "created_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "response_plan_versions",
        sa.Column(
            "response_plan_id",
            uuid,
            sa.ForeignKey("response_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("body_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        constraints=(sa.UniqueConstraint("response_plan_id", "version", name="uq_plan_version"),),
    )
    _table(
        "tasks",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "response_plan_version_id",
            uuid,
            sa.ForeignKey("response_plan_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "location_id", uuid, sa.ForeignKey("locations.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="assigned"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "task_assignments",
        sa.Column("task_id", uuid, sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        constraints=(sa.UniqueConstraint("task_id", "user_id", name="uq_task_assignment"),),
    )
    _table(
        "task_evidence",
        sa.Column("task_id", uuid, sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "uploaded_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("object_key", sa.String(1024), nullable=True),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=True),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "approvals",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "response_plan_version_id",
            uuid,
            sa.ForeignKey("response_plan_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("decision", sa.String(40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    _table(
        "escalations",
        sa.Column("task_id", uuid, sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        constraints=(sa.UniqueConstraint("task_id", "level", name="uq_task_escalation_level"),),
    )
    _table(
        "incident_reports",
        sa.Column(
            "incident_id", uuid, sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "generated_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_final", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("content_json", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    for name in (
        "organization_incident_policies",
        "incidents",
        "incident_sources",
        "incident_facts",
        "fact_evidence",
        "response_plans",
        "response_plan_versions",
        "tasks",
        "task_assignments",
        "task_evidence",
        "approvals",
        "escalations",
        "incident_reports",
    ):
        column = "organization_id"
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {name}_tenant_isolation ON {name} USING ({column}::text = current_setting('app.organization_id', true)) WITH CHECK ({column}::text = current_setting('app.organization_id', true))"
        )


def downgrade() -> None:
    for name in (
        "incident_reports",
        "escalations",
        "approvals",
        "task_evidence",
        "task_assignments",
        "tasks",
        "response_plan_versions",
        "response_plans",
        "fact_evidence",
        "incident_facts",
        "incident_sources",
        "incidents",
        "organization_incident_policies",
    ):
        op.drop_table(name)
