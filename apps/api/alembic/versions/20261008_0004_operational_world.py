"""Add the Phase 3 operational-world and CSV-import tables.

Revision ID: 20261008_0004
Revises: 20261007_0003
Create Date: 2026-10-08
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261008_0004"
down_revision = "20261007_0003"
branch_labels = None
depends_on = None


def _tenant_table(
    name: str, *columns: sa.Column[object], constraints: tuple[object, ...] = ()
) -> None:
    uuid = postgresql.UUID(as_uuid=True)
    now = sa.text("CURRENT_TIMESTAMP")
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
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        *constraints,
    )


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    numeric = sa.Numeric(14, 3)

    _tenant_table(
        "locations",
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("location_type", sa.String(32), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        constraints=(sa.UniqueConstraint("organization_id", "code", name="uq_location_org_code"),),
    )
    _tenant_table(
        "suppliers",
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("normalized_name", sa.String(160), nullable=False),
        sa.Column("gstin", sa.String(24), nullable=True),
        constraints=(
            sa.UniqueConstraint("organization_id", "normalized_name", name="uq_supplier_org_name"),
        ),
    )
    _tenant_table(
        "supplier_products",
        sa.Column(
            "supplier_id", uuid, sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("sku", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("unit_of_measure", sa.String(24), nullable=False),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "supplier_id", "sku", name="uq_supplier_product_sku"
            ),
        ),
    )
    _tenant_table(
        "ingredients",
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("default_unit", sa.String(24), nullable=False),
        constraints=(
            sa.UniqueConstraint("organization_id", "name", name="uq_ingredient_org_name"),
        ),
    )
    _tenant_table(
        "product_aliases",
        sa.Column(
            "supplier_product_id",
            uuid,
            sa.ForeignKey("supplier_products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias", sa.String(160), nullable=False),
        sa.Column("normalized_alias", sa.String(160), nullable=False),
        constraints=(
            sa.UniqueConstraint("organization_id", "alias", name="uq_product_alias_org_alias"),
        ),
    )
    _tenant_table(
        "recipes",
        sa.Column("name", sa.String(160), nullable=False),
        constraints=(sa.UniqueConstraint("organization_id", "name", name="uq_recipe_org_name"),),
    )
    _tenant_table(
        "recipe_versions",
        sa.Column(
            "recipe_id", uuid, sa.ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "recipe_id", "version", name="uq_recipe_version"
            ),
        ),
    )
    _tenant_table(
        "recipe_ingredients",
        sa.Column(
            "recipe_version_id",
            uuid,
            sa.ForeignKey("recipe_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ingredient_id",
            uuid,
            sa.ForeignKey("ingredients.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", numeric, nullable=False),
        sa.Column("unit_of_measure", sa.String(24), nullable=False),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "recipe_version_id", "ingredient_id", name="uq_recipe_ingredient"
            ),
        ),
    )
    _tenant_table(
        "menu_items",
        sa.Column(
            "recipe_version_id",
            uuid,
            sa.ForeignKey("recipe_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        constraints=(sa.UniqueConstraint("organization_id", "name", name="uq_menu_item_org_name"),),
    )
    _tenant_table(
        "purchase_references",
        sa.Column(
            "supplier_id", uuid, sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("reference_number", sa.String(80), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("source_reference", sa.String(200), nullable=True),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "reference_number", name="uq_purchase_reference"
            ),
        ),
    )
    _tenant_table(
        "goods_receipts",
        sa.Column(
            "purchase_reference_id",
            uuid,
            sa.ForeignKey("purchase_references.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "location_id", uuid, sa.ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("receipt_number", sa.String(80), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        constraints=(
            sa.UniqueConstraint("organization_id", "receipt_number", name="uq_goods_receipt"),
        ),
    )
    _tenant_table(
        "batches",
        sa.Column(
            "supplier_product_id",
            uuid,
            sa.ForeignKey("supplier_products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "goods_receipt_id",
            uuid,
            sa.ForeignKey("goods_receipts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("batch_code", sa.String(100), nullable=False),
        sa.Column("manufactured_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "supplier_product_id", "batch_code", name="uq_batch_product_code"
            ),
        ),
    )
    _tenant_table(
        "inventory_events",
        sa.Column(
            "batch_id", uuid, sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "location_id", uuid, sa.ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("quantity_delta", numeric, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_reference", sa.String(200), nullable=True),
        sa.Column("import_row_id", uuid, nullable=True),
    )
    _tenant_table(
        "stock_balances",
        sa.Column(
            "batch_id", uuid, sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "location_id", uuid, sa.ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("quantity_on_hand", numeric, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "batch_id", "location_id", name="uq_stock_balance"
            ),
        ),
    )
    _tenant_table(
        "transfers",
        sa.Column(
            "batch_id", uuid, sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "from_location_id",
            uuid,
            sa.ForeignKey("locations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "to_location_id",
            uuid,
            sa.ForeignKey("locations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reference_number", sa.String(80), nullable=False),
        sa.Column("quantity", numeric, nullable=False),
        sa.Column("transferred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        constraints=(
            sa.UniqueConstraint(
                "organization_id", "reference_number", name="uq_transfer_reference"
            ),
        ),
    )
    _tenant_table(
        "import_jobs",
        sa.Column(
            "initiated_by_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(40), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="previewed"),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        constraints=(
            sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_import_idempotency"),
        ),
    )
    _tenant_table(
        "import_rows",
        sa.Column(
            "import_job_id",
            uuid,
            sa.ForeignKey("import_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "errors_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        constraints=(
            sa.UniqueConstraint("import_job_id", "row_number", name="uq_import_row_number"),
        ),
    )

    for table_name in (
        "locations",
        "suppliers",
        "supplier_products",
        "ingredients",
        "product_aliases",
        "recipes",
        "recipe_versions",
        "recipe_ingredients",
        "menu_items",
        "purchase_references",
        "goods_receipts",
        "batches",
        "inventory_events",
        "stock_balances",
        "transfers",
        "import_jobs",
        "import_rows",
    ):
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation ON {table_name}
            USING (organization_id::text = current_setting('app.organization_id', true))
            WITH CHECK (organization_id::text = current_setting('app.organization_id', true))
            """
        )


def downgrade() -> None:
    for table_name in (
        "import_rows",
        "import_jobs",
        "transfers",
        "stock_balances",
        "inventory_events",
        "batches",
        "goods_receipts",
        "purchase_references",
        "menu_items",
        "recipe_ingredients",
        "recipe_versions",
        "recipes",
        "product_aliases",
        "ingredients",
        "supplier_products",
        "suppliers",
        "locations",
    ):
        op.drop_table(table_name)
