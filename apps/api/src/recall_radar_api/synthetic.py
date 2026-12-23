"""Deterministic Phase 3 synthetic operational world and gold-truth export."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from recall_radar_api.config import get_settings
from recall_radar_api.db.models import (
    Batch,
    GoodsReceipt,
    Ingredient,
    InventoryEvent,
    Location,
    MenuItem,
    OrganizationDirectory,
    ProductAlias,
    PurchaseReference,
    Recipe,
    RecipeIngredient,
    RecipeVersion,
    StockBalance,
    Supplier,
    SupplierProduct,
    Transfer,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key

_SEED_SLUGS = ("northstar-demo", "southwind-demo")


def _now() -> datetime:
    return datetime(2026, 1, 15, 9, 0, tzinfo=UTC)


async def _expand_restaurant_world(session: AsyncSession, organization_id: UUID) -> None:
    """Add a realistic, idempotent restaurant-chain dataset without touching user data.

    The original coconut-milk scenario remains deliberately small and stable for
    gold-truth traceability tests. This companion dataset gives demos a more
    credible multi-city operating world while using the database's natural
    business keys to make repeated seeds safe.
    """
    locations = {
        item.code: item
        for item in await session.scalars(
            select(Location).where(Location.organization_id == organization_id)
        )
    }
    for code, name, location_type, city in (
        ("WH-BLR-01", "Bengaluru Dry Goods Warehouse", "warehouse", "Bengaluru"),
        ("CK-MUM-01", "Mumbai Central Kitchen", "central_kitchen", "Mumbai"),
        ("OUT-MUM-01", "Bandra Outlet", "outlet", "Mumbai"),
        ("OUT-HYD-01", "Banjara Hills Outlet", "outlet", "Hyderabad"),
        ("OUT-DEL-01", "Khan Market Outlet", "outlet", "New Delhi"),
        ("OUT-CHE-01", "Alwarpet Outlet", "outlet", "Chennai"),
    ):
        if code not in locations:
            location = Location(
                organization_id=organization_id,
                code=code,
                name=name,
                location_type=location_type,
                city=city,
            )
            session.add(location)
            locations[code] = location
    await session.flush()

    suppliers = {
        item.normalized_name: item
        for item in await session.scalars(
            select(Supplier).where(Supplier.organization_id == organization_id)
        )
    }
    for name, gstin in (
        ("FreshFields Produce LLP", "29AABFF1010Q1ZP"),
        ("SpiceRoute Ingredients Pvt. Ltd.", "27AARCS2222B1ZQ"),
        ("DairyHill Foods Ltd.", "33AADCD3333C1ZR"),
        ("GrainCraft Staples Pvt. Ltd.", "07AACCG4444D1ZS"),
        ("SunHarvest Oils LLP", "36AALFS5555E1ZT"),
    ):
        normalized = name.casefold()
        if normalized not in suppliers:
            supplier = Supplier(
                organization_id=organization_id,
                name=name,
                normalized_name=normalized,
                gstin=gstin,
            )
            session.add(supplier)
            suppliers[normalized] = supplier
    await session.flush()

    ingredients = {
        item.name: item
        for item in await session.scalars(
            select(Ingredient).where(Ingredient.organization_id == organization_id)
        )
    }
    for name, unit in (
        ("Tomato", "kg"),
        ("Onion", "kg"),
        ("Garam masala", "g"),
        ("Paneer", "kg"),
        ("Yogurt", "kg"),
        ("Basmati rice", "kg"),
        ("Vegetable oil", "l"),
    ):
        if name not in ingredients:
            ingredient = Ingredient(organization_id=organization_id, name=name, default_unit=unit)
            session.add(ingredient)
            ingredients[name] = ingredient
    await session.flush()

    product_specs = (
        ("freshfields produce llp", "TOM-5KG", "Tomato 5 kg crate", "kg", "Tomato", "Fresh tomato"),
        ("freshfields produce llp", "ONI-5KG", "Onion 5 kg sack", "kg", "Onion", "Red onion"),
        (
            "spiceroute ingredients pvt. ltd.",
            "GM-1KG",
            "Garam Masala 1 kg",
            "g",
            "Garam masala",
            "Restaurant garam masala",
        ),
        ("dairyhill foods ltd.", "PAN-1KG", "Paneer 1 kg block", "kg", "Paneer", "Fresh paneer"),
        ("dairyhill foods ltd.", "CUR-5KG", "Yogurt 5 kg tub", "kg", "Yogurt", "Natural yogurt"),
        (
            "graincraft staples pvt. ltd.",
            "RICE-25KG",
            "Basmati Rice 25 kg",
            "kg",
            "Basmati rice",
            "Aged basmati",
        ),
        (
            "sunharvest oils llp",
            "OIL-15L",
            "Vegetable Oil 15 L",
            "l",
            "Vegetable oil",
            "Kitchen cooking oil",
        ),
    )
    products = {
        item.sku: item
        for item in await session.scalars(
            select(SupplierProduct).where(SupplierProduct.organization_id == organization_id)
        )
    }
    for supplier_name, sku, name, unit, ingredient_name, _alias in product_specs:
        if sku not in products:
            product = SupplierProduct(
                organization_id=organization_id,
                supplier_id=suppliers[supplier_name].id,
                ingredient_id=ingredients[ingredient_name].id,
                sku=sku,
                name=name,
                unit_of_measure=unit,
            )
            session.add(product)
            products[sku] = product
    await session.flush()

    aliases = {
        item.alias
        for item in await session.scalars(
            select(ProductAlias).where(ProductAlias.organization_id == organization_id)
        )
    }
    for _, sku, _, _, _, alias in product_specs:
        if alias not in aliases:
            session.add(
                ProductAlias(
                    organization_id=organization_id,
                    supplier_product_id=products[sku].id,
                    alias=alias,
                    normalized_alias=alias.casefold(),
                )
            )

    recipe_specs = (
        (
            "Paneer Tikka Masala",
            "Paneer Tikka Masala Bowl",
            (
                ("Paneer", 0.22, "kg"),
                ("Tomato", 0.18, "kg"),
                ("Yogurt", 0.08, "kg"),
                ("Garam masala", 12, "g"),
            ),
        ),
        (
            "Vegetable Biryani",
            "Vegetable Biryani Bowl",
            (
                ("Basmati rice", 0.18, "kg"),
                ("Onion", 0.08, "kg"),
                ("Vegetable oil", 0.02, "l"),
                ("Garam masala", 8, "g"),
            ),
        ),
        (
            "Tomato Onion Salad",
            "Tomato Onion Salad",
            (("Tomato", 0.14, "kg"), ("Onion", 0.06, "kg")),
        ),
        (
            "Paneer Rice Bowl",
            "Paneer Rice Bowl",
            (("Paneer", 0.16, "kg"), ("Basmati rice", 0.15, "kg"), ("Garam masala", 6, "g")),
        ),
        ("Yogurt Rice", "Yogurt Rice Bowl", (("Yogurt", 0.16, "kg"), ("Basmati rice", 0.14, "kg"))),
        (
            "Spiced Tomato Rice",
            "Spiced Tomato Rice Bowl",
            (
                ("Tomato", 0.16, "kg"),
                ("Basmati rice", 0.16, "kg"),
                ("Vegetable oil", 0.02, "l"),
                ("Garam masala", 7, "g"),
            ),
        ),
    )
    recipes = {
        item.name: item
        for item in await session.scalars(
            select(Recipe).where(Recipe.organization_id == organization_id)
        )
    }
    for recipe_name, menu_name, composition in recipe_specs:
        if recipe_name in recipes:
            continue
        recipe = Recipe(organization_id=organization_id, name=recipe_name)
        session.add(recipe)
        await session.flush()
        version = RecipeVersion(
            organization_id=organization_id,
            recipe_id=recipe.id,
            version=1,
            status="active",
            effective_from=date(2026, 1, 1),
        )
        session.add(version)
        await session.flush()
        session.add_all(
            [
                RecipeIngredient(
                    organization_id=organization_id,
                    recipe_version_id=version.id,
                    ingredient_id=ingredients[ingredient_name].id,
                    quantity=quantity,
                    unit_of_measure=unit,
                )
                for ingredient_name, quantity, unit in composition
            ]
        )
        session.add(
            MenuItem(
                organization_id=organization_id,
                recipe_version_id=version.id,
                name=menu_name,
            )
        )

    batch_specs = (
        (
            "TOM-5KG",
            "TOM-2026-0110",
            "freshfields produce llp",
            "PUR-FF-2026-0110",
            "GRN-FF-2026-0110",
            "CK-BLR-01",
            450,
            "OUT-BLR-01",
            90,
        ),
        (
            "ONI-5KG",
            "ONI-2026-0110",
            "freshfields produce llp",
            "PUR-FF-2026-0111",
            "GRN-FF-2026-0111",
            "CK-BLR-01",
            380,
            "OUT-MUM-01",
            75,
        ),
        (
            "GM-1KG",
            "GM-2026-0108",
            "spiceroute ingredients pvt. ltd.",
            "PUR-SR-2026-0108",
            "GRN-SR-2026-0108",
            "WH-BLR-01",
            90,
            "CK-BLR-01",
            20,
        ),
        (
            "PAN-1KG",
            "PAN-2026-0112",
            "dairyhill foods ltd.",
            "PUR-DH-2026-0112",
            "GRN-DH-2026-0112",
            "CK-BLR-01",
            200,
            "OUT-HYD-01",
            40,
        ),
        (
            "CUR-5KG",
            "CUR-2026-0112",
            "dairyhill foods ltd.",
            "PUR-DH-2026-0113",
            "GRN-DH-2026-0113",
            "CK-MUM-01",
            160,
            "OUT-MUM-01",
            35,
        ),
        (
            "RICE-25KG",
            "RICE-2026-0105",
            "graincraft staples pvt. ltd.",
            "PUR-GC-2026-0105",
            "GRN-GC-2026-0105",
            "WH-BLR-01",
            800,
            "OUT-DEL-01",
            150,
        ),
        (
            "OIL-15L",
            "OIL-2026-0106",
            "sunharvest oils llp",
            "PUR-SH-2026-0106",
            "GRN-SH-2026-0106",
            "WH-BLR-01",
            300,
            "OUT-CHE-01",
            60,
        ),
    )
    known_batches = {
        item.batch_code: item
        for item in await session.scalars(
            select(Batch).where(Batch.organization_id == organization_id)
        )
    }
    for (
        sku,
        batch_code,
        supplier_name,
        purchase_number,
        receipt_number,
        from_code,
        received_quantity,
        to_code,
        transfer_quantity,
    ) in batch_specs:
        if batch_code in known_batches:
            continue
        purchase = PurchaseReference(
            organization_id=organization_id,
            supplier_id=suppliers[supplier_name].id,
            reference_number=purchase_number,
            invoice_date=date(2026, 1, 10),
            source_reference=f"GST invoice for {sku}",
        )
        session.add(purchase)
        await session.flush()
        receipt = GoodsReceipt(
            organization_id=organization_id,
            purchase_reference_id=purchase.id,
            location_id=locations[from_code].id,
            receipt_number=receipt_number,
            received_at=_now(),
        )
        session.add(receipt)
        await session.flush()
        batch = Batch(
            organization_id=organization_id,
            supplier_product_id=products[sku].id,
            goods_receipt_id=receipt.id,
            batch_code=batch_code,
            manufactured_on=date(2025, 12, 20),
            expires_on=date(2026, 6, 20),
        )
        session.add(batch)
        await session.flush()
        session.add_all(
            [
                InventoryEvent(
                    organization_id=organization_id,
                    batch_id=batch.id,
                    location_id=locations[from_code].id,
                    event_type="receipt",
                    quantity_delta=received_quantity,
                    occurred_at=_now(),
                    source_reference=receipt_number,
                ),
                InventoryEvent(
                    organization_id=organization_id,
                    batch_id=batch.id,
                    location_id=locations[to_code].id,
                    event_type="transfer_in",
                    quantity_delta=transfer_quantity,
                    occurred_at=_now(),
                    source_reference=f"TRF-{batch_code}",
                ),
                StockBalance(
                    organization_id=organization_id,
                    batch_id=batch.id,
                    location_id=locations[from_code].id,
                    quantity_on_hand=received_quantity - transfer_quantity,
                ),
                StockBalance(
                    organization_id=organization_id,
                    batch_id=batch.id,
                    location_id=locations[to_code].id,
                    quantity_on_hand=transfer_quantity,
                ),
                Transfer(
                    organization_id=organization_id,
                    batch_id=batch.id,
                    from_location_id=locations[from_code].id,
                    to_location_id=locations[to_code].id,
                    reference_number=f"TRF-{batch_code}",
                    quantity=transfer_quantity,
                    transferred_at=_now(),
                ),
            ]
        )


async def _seed_organization(
    session_factory: async_sessionmaker[AsyncSession],
    organization_id: UUID,
    storage: TenantObjectStorage,
) -> None:
    ids = {
        name: uuid4()
        for name in (
            "central",
            "outlet_one",
            "outlet_two",
            "supplier",
            "product",
            "ingredient",
            "recipe",
            "recipe_v1",
            "recipe_v2",
            "menu",
            "purchase",
            "receipt",
            "batch_recalled",
            "batch_excluded",
            "transfer",
        )
    }
    async with session_factory() as session, session.begin():
        await set_tenant_context(session, organization_id)
        existing = await session.scalar(
            select(Location.id).where(Location.organization_id == organization_id).limit(1)
        )
        if existing is None:
            central = Location(
                id=ids["central"],
                organization_id=organization_id,
                code="CK-BLR-01",
                name="Bengaluru Central Kitchen",
                location_type="central_kitchen",
                city="Bengaluru",
            )
            outlet_one = Location(
                id=ids["outlet_one"],
                organization_id=organization_id,
                code="OUT-BLR-01",
                name="Indiranagar Outlet",
                location_type="outlet",
                city="Bengaluru",
            )
            outlet_two = Location(
                id=ids["outlet_two"],
                organization_id=organization_id,
                code="OUT-PUN-01",
                name="Koregaon Park Outlet",
                location_type="outlet",
                city="Pune",
            )
            supplier = Supplier(
                id=ids["supplier"],
                organization_id=organization_id,
                name="CocoNut Foods Pvt. Ltd.",
                normalized_name="coconut foods pvt ltd",
                gstin="29AACCC1234A1Z5",
            )
            product = SupplierProduct(
                id=ids["product"],
                organization_id=organization_id,
                supplier_id=supplier.id,
                sku="CN-400ML",
                name="Coconut Milk 400 ml",
                unit_of_measure="ml",
            )
            ingredient = Ingredient(
                id=ids["ingredient"],
                organization_id=organization_id,
                name="Coconut milk",
                default_unit="ml",
            )
            product.ingredient_id = ingredient.id
            recipe = Recipe(
                id=ids["recipe"], organization_id=organization_id, name="Thai Coconut Curry"
            )
            recipe_v1 = RecipeVersion(
                id=ids["recipe_v1"],
                organization_id=organization_id,
                recipe_id=recipe.id,
                version=1,
                status="superseded",
                effective_from=date(2025, 8, 1),
            )
            recipe_v2 = RecipeVersion(
                id=ids["recipe_v2"],
                organization_id=organization_id,
                recipe_id=recipe.id,
                version=2,
                status="active",
                effective_from=date(2025, 12, 1),
            )
            purchase = PurchaseReference(
                id=ids["purchase"],
                organization_id=organization_id,
                supplier_id=supplier.id,
                reference_number="GST-INV-2026-001",
                invoice_date=date(2026, 1, 2),
                source_reference="GST invoice 29AACCC1234A1Z5",
            )
            receipt = GoodsReceipt(
                id=ids["receipt"],
                organization_id=organization_id,
                purchase_reference_id=purchase.id,
                location_id=central.id,
                receipt_number="GRN-2026-001",
                received_at=_now(),
            )
            recalled_batch = Batch(
                id=ids["batch_recalled"],
                organization_id=organization_id,
                supplier_product_id=product.id,
                goods_receipt_id=receipt.id,
                batch_code="CM-2401-R",
                manufactured_on=date(2025, 12, 20),
                expires_on=date(2026, 6, 20),
            )
            excluded_batch = Batch(
                id=ids["batch_excluded"],
                organization_id=organization_id,
                supplier_product_id=product.id,
                goods_receipt_id=receipt.id,
                batch_code="CM-2402-SAFE",
                manufactured_on=date(2025, 12, 28),
                expires_on=date(2026, 6, 28),
            )
            # Explicit flush boundaries preserve the relational source-of-truth
            # order even though these lightweight models omit ORM relationships.
            session.add_all([central, outlet_one, outlet_two, supplier, ingredient, recipe])
            await session.flush()
            session.add_all([product, recipe_v1, recipe_v2, purchase])
            await session.flush()
            session.add(receipt)
            await session.flush()
            session.add_all([recalled_batch, excluded_batch])
            await session.flush()
            session.add_all(
                [
                    ProductAlias(
                        id=uuid4(),
                        organization_id=organization_id,
                        supplier_product_id=product.id,
                        alias="Coconut Milk",
                        normalized_alias="coconut milk",
                    ),
                    ProductAlias(
                        id=uuid4(),
                        organization_id=organization_id,
                        supplier_product_id=product.id,
                        alias="CocoNut Milc",
                        normalized_alias="coconut milc",
                    ),
                    RecipeIngredient(
                        id=uuid4(),
                        organization_id=organization_id,
                        recipe_version_id=recipe_v1.id,
                        ingredient_id=ingredient.id,
                        quantity=180,
                        unit_of_measure="ml",
                    ),
                    RecipeIngredient(
                        id=uuid4(),
                        organization_id=organization_id,
                        recipe_version_id=recipe_v2.id,
                        ingredient_id=ingredient.id,
                        quantity=200,
                        unit_of_measure="ml",
                    ),
                    MenuItem(
                        id=ids["menu"],
                        organization_id=organization_id,
                        recipe_version_id=recipe_v2.id,
                        name="Thai Coconut Curry Bowl",
                    ),
                    InventoryEvent(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=central.id,
                        event_type="receipt",
                        quantity_delta=12000,
                        occurred_at=_now(),
                        source_reference="GRN-2026-001",
                    ),
                    InventoryEvent(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=outlet_one.id,
                        event_type="transfer_in",
                        quantity_delta=3000,
                        occurred_at=_now(),
                        source_reference="TRF-2026-001",
                    ),
                    InventoryEvent(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=outlet_two.id,
                        event_type="transfer_in",
                        quantity_delta=2000,
                        occurred_at=_now(),
                        source_reference="TRF-2026-002",
                    ),
                    InventoryEvent(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=excluded_batch.id,
                        location_id=central.id,
                        event_type="receipt",
                        quantity_delta=6000,
                        occurred_at=_now(),
                        source_reference="GRN-2026-001",
                    ),
                    StockBalance(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=central.id,
                        quantity_on_hand=7000,
                    ),
                    StockBalance(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=outlet_one.id,
                        quantity_on_hand=2800,
                    ),
                    StockBalance(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        location_id=outlet_two.id,
                        quantity_on_hand=1800,
                    ),
                    StockBalance(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=excluded_batch.id,
                        location_id=central.id,
                        quantity_on_hand=6000,
                    ),
                    Transfer(
                        id=ids["transfer"],
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        from_location_id=central.id,
                        to_location_id=outlet_one.id,
                        reference_number="TRF-2026-001",
                        quantity=3000,
                        transferred_at=_now(),
                    ),
                    Transfer(
                        id=uuid4(),
                        organization_id=organization_id,
                        batch_id=recalled_batch.id,
                        from_location_id=central.id,
                        to_location_id=outlet_two.id,
                        reference_number="TRF-2026-002",
                        quantity=2000,
                        transferred_at=_now(),
                    ),
                ]
            )
        else:
            existing_product = await session.scalar(
                select(SupplierProduct).where(SupplierProduct.organization_id == organization_id)
            )
            existing_ingredient = await session.scalar(
                select(Ingredient).where(Ingredient.organization_id == organization_id)
            )
            if (
                existing_product is not None
                and existing_ingredient is not None
                and existing_product.ingredient_id is None
            ):
                existing_product.ingredient_id = existing_ingredient.id
            result = await session.execute(
                select(Batch.id, Batch.batch_code).where(Batch.organization_id == organization_id)
            )
            batches = {batch_code: str(batch_id) for batch_id, batch_code in result}
            location_result = await session.execute(
                select(Location.id, Location.code).where(
                    Location.organization_id == organization_id
                )
            )
            locations = {code: str(location_id) for location_id, code in location_result}
            coconut_recipe_id = await session.scalar(
                select(Recipe.id).where(
                    Recipe.organization_id == organization_id,
                    Recipe.name == "Thai Coconut Curry",
                )
            )
            recipe_version_id = await session.scalar(
                select(RecipeVersion.id).where(
                    RecipeVersion.organization_id == organization_id,
                    RecipeVersion.recipe_id == coconut_recipe_id,
                    RecipeVersion.status == "active",
                )
            )
            menu_id = await session.scalar(
                select(MenuItem.id).where(
                    MenuItem.organization_id == organization_id,
                    MenuItem.name == "Thai Coconut Curry Bowl",
                )
            )
            ids = {
                **ids,
                "batch_recalled": UUID(batches["CM-2401-R"]),
                "batch_excluded": UUID(batches["CM-2402-SAFE"]),
                "recipe_v2": recipe_version_id or ids["recipe_v2"],
                "menu": menu_id or ids["menu"],
                "central": UUID(locations["CK-BLR-01"]),
                "outlet_one": UUID(locations["OUT-BLR-01"]),
                "outlet_two": UUID(locations["OUT-PUN-01"]),
            }

        await _expand_restaurant_world(session, organization_id)

    gold_truth = {
        "dataset": "synthetic",
        "schema_version": 1,
        "scenario_id": "coconut-milk-recall-CM-2401-R",
        "correct_facts": {
            "supplier_alias": "CocoNut Milc",
            "batch_code": "CM-2401-R",
            "severity": "high",
        },
        "affected_batches": [str(ids["batch_recalled"])],
        "affected_locations": [str(ids["central"]), str(ids["outlet_one"]), str(ids["outlet_two"])],
        "affected_recipe_versions": [str(ids["recipe_v2"])],
        "affected_menu_items": [str(ids["menu"])],
        "expected_exclusions": [str(ids["batch_excluded"])],
        "expected_transfers": ["TRF-2026-001", "TRF-2026-002"],
    }
    for suffix, content, content_type in (
        (
            "synthetic/gold-truth.json",
            json.dumps(gold_truth, sort_keys=True).encode(),
            "application/json",
        ),
        (
            "synthetic/notices/recall-notice-en.pdf",
            b"%PDF-1.4\n% synthetic English recall notice for CM-2401-R\n",
            "application/pdf",
        ),
        (
            "synthetic/notices/recall-notice-hi.txt",
            "कृत्रिम रिकॉल सूचना: बैच CM-2401-R को अलग रखें।".encode(),
            "text/plain",
        ),
        (
            "synthetic/notices/recall-notice-mixed.txt",
            "Synthetic recall / कृत्रिम सूचना: CocoNut Milc CM-2401-R".encode(),
            "text/plain",
        ),
        (
            "synthetic/notices/blurred-scan.pgm",
            b"P2\n# synthetic blurred scan\n2 2\n255\n120 121\n122 121\n",
            "image/x-portable-graymap",
        ),
        (
            "synthetic/notices/malformed-document.bin",
            b"SYNTHETIC-MALFORMED-DOCUMENT\x00",
            "application/octet-stream",
        ),
    ):
        storage.put_bytes(build_tenant_object_key(organization_id, suffix), content, content_type)


async def seed_synthetic_world() -> None:
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("Synthetic Phase 3 data can only be seeded in development.")
    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = TenantObjectStorage(settings)
    try:
        async with session_factory() as session:
            directories = list(
                await session.scalars(
                    select(OrganizationDirectory).where(OrganizationDirectory.slug.in_(_SEED_SLUGS))
                )
            )
        if len(directories) != len(_SEED_SLUGS):
            raise RuntimeError(
                "Run the Phase 2 development seed before the Phase 3 synthetic seed."
            )
        for directory in directories:
            await _seed_organization(session_factory, directory.organization_id, storage)
            print(f"Seeded synthetic operational world for {directory.slug}.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_synthetic_world())
