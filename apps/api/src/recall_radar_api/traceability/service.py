"""Pure SQL/business-rule impact traversal; no model or vector dependency."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.db.models import (
    AuditEvent,
    Batch,
    GoodsReceipt,
    ImpactDecision,
    ImpactEdge,
    ImpactNode,
    ImpactRun,
    Ingredient,
    InventoryEvent,
    Location,
    MenuItem,
    ProductAlias,
    PurchaseReference,
    Recipe,
    RecipeIngredient,
    RecipeVersion,
    Supplier,
    SupplierProduct,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.traceability.schemas import (
    ImpactEdgeResponse,
    ImpactNodeResponse,
    ImpactRunRequest,
    ImpactRunResponse,
)


def normalize_identifier(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


@dataclass(frozen=True)
class Candidate:
    batch: Batch
    product: SupplierProduct
    supplier: Supplier
    receipt: GoodsReceipt
    purchase: PurchaseReference
    ingredient: Ingredient | None
    classification: str
    exclusion_reason: str | None


class TraceabilityService:
    def __init__(self, *, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def run(
        self, *, context: AuthContext, request: ImpactRunRequest, request_id: str
    ) -> ImpactRunResponse:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            candidates = await self._candidates(session, context.organization_id, request)
            nodes, edges = await self._build_graph(session, context.organization_id, candidates)
            snapshot = {"query": request.model_dump(mode="json"), "nodes": nodes, "edges": edges}
            snapshot_sha256 = hashlib.sha256(
                json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            run = ImpactRun(
                id=uuid4(),
                organization_id=context.organization_id,
                initiated_by_user_id=context.user_id,
                query_json=request.model_dump(mode="json"),
                status="completed",
                snapshot_json=snapshot,
                snapshot_sha256=snapshot_sha256,
            )
            session.add(run)
            await session.flush()
            persisted_nodes = await self._persist_graph(
                session, context.organization_id, run.id, nodes, edges
            )
            session.add(
                ImpactDecision(
                    organization_id=context.organization_id,
                    impact_run_id=run.id,
                    actor_user_id=context.user_id,
                    rationale="Immutable deterministic analysis snapshot.",
                    snapshot_json=snapshot,
                    snapshot_sha256=snapshot_sha256,
                )
            )
            session.add(
                AuditEvent(
                    organization_id=context.organization_id,
                    actor_user_id=context.user_id,
                    event_type="traceability.impact_run",
                    outcome="success",
                    target_type="impact_run",
                    target_id=str(run.id),
                    request_id=request_id,
                    metadata_json={"snapshot": snapshot_sha256},
                )
            )
            await session.flush()
            return self._response(run, persisted_nodes, edges)

    async def get(self, *, context: AuthContext, impact_run_id: UUID) -> ImpactRunResponse:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            run = await session.scalar(
                select(ImpactRun).where(
                    ImpactRun.id == impact_run_id,
                    ImpactRun.organization_id == context.organization_id,
                )
            )
            if run is None:
                raise DomainError(404, "impact_run_not_found", "The impact run was not found.")
            nodes = list(
                await session.scalars(select(ImpactNode).where(ImpactNode.impact_run_id == run.id))
            )
            edges = list(
                await session.scalars(select(ImpactEdge).where(ImpactEdge.impact_run_id == run.id))
            )
            return ImpactRunResponse(
                id=run.id,
                status=run.status,
                snapshot_sha256=run.snapshot_sha256,
                created_at=run.created_at,
                nodes=[self._node_response(node) for node in nodes],
                edges=[
                    ImpactEdgeResponse(
                        from_node_id=edge.from_node_id,
                        to_node_id=edge.to_node_id,
                        edge_type=edge.edge_type,
                        explanation=edge.explanation,
                    )
                    for edge in edges
                ],
            )

    async def _candidates(
        self, session: AsyncSession, organization_id: UUID, request: ImpactRunRequest
    ) -> list[Candidate]:
        rows = await session.execute(
            select(Batch, SupplierProduct, Supplier, GoodsReceipt, PurchaseReference, Ingredient)
            .join(SupplierProduct, SupplierProduct.id == Batch.supplier_product_id)
            .join(Supplier, Supplier.id == SupplierProduct.supplier_id)
            .join(GoodsReceipt, GoodsReceipt.id == Batch.goods_receipt_id)
            .join(PurchaseReference, PurchaseReference.id == GoodsReceipt.purchase_reference_id)
            .outerjoin(Ingredient, Ingredient.id == SupplierProduct.ingredient_id)
            .where(Batch.organization_id == organization_id)
        )
        aliases = list(
            await session.scalars(
                select(ProductAlias).where(ProductAlias.organization_id == organization_id)
            )
        )
        aliases_by_product: dict[UUID, set[str]] = {}
        for alias in aliases:
            aliases_by_product.setdefault(alias.supplier_product_id, set()).add(
                normalize_identifier(alias.alias)
            )
        wanted = normalize_identifier(request.batch_identifier)
        preliminary: list[Candidate] = []
        for batch, product, supplier, receipt, purchase, ingredient in rows:
            identifier_class = (
                "exact" if batch.batch_code == request.batch_identifier.strip() else "probable"
            )
            if normalize_identifier(batch.batch_code) != wanted:
                identifier_class = "excluded"
            failures = self._constraint_failures(
                request,
                batch,
                product,
                supplier,
                receipt,
                aliases_by_product.get(product.id, set()),
            )
            if request.location_id is not None:
                at_location = await session.scalar(
                    select(InventoryEvent.id).where(
                        InventoryEvent.batch_id == batch.id,
                        InventoryEvent.location_id == request.location_id,
                    )
                )
                if at_location is None:
                    failures.append("location constraint does not match any stock event")
            preliminary.append(
                Candidate(
                    batch=batch,
                    product=product,
                    supplier=supplier,
                    receipt=receipt,
                    purchase=purchase,
                    ingredient=ingredient,
                    classification=identifier_class if not failures else "excluded",
                    exclusion_reason="; ".join(failures)
                    if failures
                    else (
                        "batch identifier does not match"
                        if identifier_class == "excluded"
                        else None
                    ),
                )
            )
        strongest = [
            candidate
            for candidate in preliminary
            if candidate.classification in {"exact", "probable"}
        ]
        if strongest and len(strongest) > 1:
            strongest = [
                Candidate(**{**candidate.__dict__, "classification": "ambiguous"})
                for candidate in strongest
            ]
            selected_ids = {candidate.batch.id for candidate in strongest}
            preliminary = [
                candidate
                if candidate.batch.id not in selected_ids
                else next(item for item in strongest if item.batch.id == candidate.batch.id)
                for candidate in preliminary
            ]
        return preliminary

    def _constraint_failures(
        self,
        request: ImpactRunRequest,
        batch: Batch,
        product: SupplierProduct,
        supplier: Supplier,
        receipt: GoodsReceipt,
        aliases: set[str],
    ) -> list[str]:
        failures: list[str] = []
        if request.supplier and normalize_identifier(request.supplier) != normalize_identifier(
            supplier.name
        ):
            failures.append("supplier constraint does not match")
        if request.product:
            product_names = {normalize_identifier(product.name), *aliases}
            if normalize_identifier(request.product) not in product_names:
                failures.append("product or alias constraint does not match")
        if request.manufactured_from and (
            batch.manufactured_on is None or batch.manufactured_on < request.manufactured_from
        ):
            failures.append("manufacture date is before range")
        if request.manufactured_to and (
            batch.manufactured_on is None or batch.manufactured_on > request.manufactured_to
        ):
            failures.append("manufacture date is after range")
        if request.expires_from and (
            batch.expires_on is None or batch.expires_on < request.expires_from
        ):
            failures.append("expiry date is before range")
        if request.expires_to and (
            batch.expires_on is None or batch.expires_on > request.expires_to
        ):
            failures.append("expiry date is after range")
        return failures

    async def _build_graph(
        self, session: AsyncSession, organization_id: UUID, candidates: Iterable[Candidate]
    ) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, str]] = []

        def add_node(
            node_type: str,
            entity_id: UUID,
            label: str,
            classification: str,
            explanation: str,
            path: list[dict[str, str]],
        ) -> str:
            key = f"{node_type}:{entity_id}"
            if key not in nodes:
                nodes[key] = {
                    "key": key,
                    "node_type": node_type,
                    "entity_id": str(entity_id),
                    "label": label,
                    "classification": classification,
                    "explanation": explanation,
                    "path": path,
                }
            return key

        def add_edge(source: str, target: str, edge_type: str, explanation: str) -> None:
            edge = {
                "from_key": source,
                "to_key": target,
                "edge_type": edge_type,
                "explanation": explanation,
            }
            if edge not in edges:
                edges.append(edge)

        for candidate in candidates:
            batch_path = [{"type": "batch", "id": str(candidate.batch.id)}]
            batch_key = add_node(
                "batch",
                candidate.batch.id,
                candidate.batch.batch_code,
                candidate.classification,
                candidate.exclusion_reason
                or f"Batch identifier matched by {candidate.classification} rule.",
                batch_path,
            )
            if candidate.classification == "excluded":
                continue
            supplier_key = add_node(
                "supplier",
                candidate.supplier.id,
                candidate.supplier.name,
                candidate.classification,
                "Supplier provides the matched product.",
                [{"type": "supplier", "id": str(candidate.supplier.id)}],
            )
            product_path = [
                {"type": "supplier", "id": str(candidate.supplier.id)},
                {"type": "supplier_product", "id": str(candidate.product.id)},
            ]
            product_key = add_node(
                "supplier_product",
                candidate.product.id,
                candidate.product.name,
                candidate.classification,
                "Supplier product is the recorded source of the batch.",
                product_path,
            )
            purchase_path = [
                *product_path,
                {"type": "purchase_reference", "id": str(candidate.purchase.id)},
            ]
            purchase_key = add_node(
                "purchase_reference",
                candidate.purchase.id,
                candidate.purchase.reference_number,
                candidate.classification,
                "Purchase reference links supplier product to receipt.",
                purchase_path,
            )
            receipt_path = [
                *purchase_path,
                {"type": "goods_receipt", "id": str(candidate.receipt.id)},
            ]
            receipt_key = add_node(
                "goods_receipt",
                candidate.receipt.id,
                candidate.receipt.receipt_number,
                candidate.classification,
                "Goods receipt records receipt of the batch.",
                receipt_path,
            )
            add_edge(supplier_key, product_key, "supplies", "Supplier provides this product.")
            add_edge(
                product_key,
                purchase_key,
                "purchased_on",
                "Product is recorded on this purchase reference.",
            )
            add_edge(
                purchase_key,
                receipt_key,
                "received_as",
                "Purchase reference produced this goods receipt.",
            )
            add_edge(receipt_key, batch_key, "contains_batch", "Goods receipt contains this batch.")
            events = list(
                await session.scalars(
                    select(InventoryEvent).where(InventoryEvent.batch_id == candidate.batch.id)
                )
            )
            for event in events:
                location = await session.scalar(
                    select(Location).where(Location.id == event.location_id)
                )
                if location is None:
                    continue
                event_path = [*batch_path, {"type": "inventory_event", "id": str(event.id)}]
                event_key = add_node(
                    "inventory_event",
                    event.id,
                    event.event_type,
                    candidate.classification,
                    f"Inventory event changed stock by {event.quantity_delta}.",
                    event_path,
                )
                location_path = [*event_path, {"type": "location", "id": str(location.id)}]
                location_key = add_node(
                    "location",
                    location.id,
                    location.name,
                    candidate.classification,
                    "Location received or recorded movement of the matched batch.",
                    location_path,
                )
                add_edge(batch_key, event_key, "stock_event", "Batch appears in this stock event.")
                add_edge(
                    event_key,
                    location_key,
                    "occurred_at",
                    "Inventory event occurred at this location.",
                )
            if candidate.ingredient is None:
                continue
            ingredient_path = [
                *product_path,
                {"type": "ingredient", "id": str(candidate.ingredient.id)},
            ]
            ingredient_key = add_node(
                "ingredient",
                candidate.ingredient.id,
                candidate.ingredient.name,
                candidate.classification,
                "Supplier product maps to this internal ingredient.",
                ingredient_path,
            )
            add_edge(
                product_key,
                ingredient_key,
                "maps_to",
                "Supplier product is mapped to the ingredient.",
            )
            recipe_rows = await session.execute(
                select(RecipeIngredient, RecipeVersion, Recipe)
                .join(RecipeVersion, RecipeVersion.id == RecipeIngredient.recipe_version_id)
                .join(Recipe, Recipe.id == RecipeVersion.recipe_id)
                .where(RecipeIngredient.ingredient_id == candidate.ingredient.id)
            )
            for recipe_ingredient, version, recipe in recipe_rows:
                recipe_key = add_node(
                    "recipe",
                    recipe.id,
                    recipe.name,
                    candidate.classification,
                    "Recipe contains a version using the affected ingredient.",
                    [{"type": "recipe", "id": str(recipe.id)}],
                )
                version_path = [
                    {"type": "recipe", "id": str(recipe.id)},
                    {"type": "recipe_version", "id": str(version.id)},
                ]
                version_key = add_node(
                    "recipe_version",
                    version.id,
                    f"{recipe.name} v{version.version}",
                    candidate.classification,
                    "Recipe version includes the affected ingredient.",
                    version_path,
                )
                add_edge(
                    ingredient_key,
                    version_key,
                    "used_by",
                    f"Ingredient quantity is {recipe_ingredient.quantity} {recipe_ingredient.unit_of_measure}.",
                )
                add_edge(recipe_key, version_key, "versioned_as", "Recipe owns this version.")
                menus = list(
                    await session.scalars(
                        select(MenuItem).where(MenuItem.recipe_version_id == version.id)
                    )
                )
                for menu in menus:
                    menu_path = [*version_path, {"type": "menu_item", "id": str(menu.id)}]
                    menu_key = add_node(
                        "menu_item",
                        menu.id,
                        menu.name,
                        candidate.classification,
                        "Menu item is derived from the affected recipe version.",
                        menu_path,
                    )
                    add_edge(
                        version_key,
                        menu_key,
                        "served_as",
                        "Recipe version is used by this menu item.",
                    )
        return list(nodes.values()), edges

    async def _persist_graph(
        self,
        session: AsyncSession,
        organization_id: UUID,
        run_id: UUID,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, str]],
    ) -> list[ImpactNode]:
        key_to_node: dict[str, ImpactNode] = {}
        for node in nodes:
            persisted = ImpactNode(
                id=uuid4(),
                organization_id=organization_id,
                impact_run_id=run_id,
                node_type=str(node["node_type"]),
                entity_id=UUID(str(node["entity_id"])),
                classification=str(node["classification"]),
                label=str(node["label"]),
                explanation=str(node["explanation"]),
                path_json=node["path"],
            )
            session.add(persisted)
            key_to_node[str(node["key"])] = persisted
        await session.flush()
        for edge in edges:
            session.add(
                ImpactEdge(
                    id=uuid4(),
                    organization_id=organization_id,
                    impact_run_id=run_id,
                    from_node_id=key_to_node[edge["from_key"]].id,
                    to_node_id=key_to_node[edge["to_key"]].id,
                    edge_type=edge["edge_type"],
                    explanation=edge["explanation"],
                )
            )
        return list(key_to_node.values())

    def _response(
        self, run: ImpactRun, nodes: list[ImpactNode], edges: list[dict[str, str]]
    ) -> ImpactRunResponse:
        by_key = {f"{node.node_type}:{node.entity_id}": node for node in nodes}
        return ImpactRunResponse(
            id=run.id,
            status=run.status,
            snapshot_sha256=run.snapshot_sha256,
            created_at=run.created_at,
            nodes=[self._node_response(node) for node in nodes],
            edges=[
                ImpactEdgeResponse(
                    from_node_id=by_key[edge["from_key"]].id,
                    to_node_id=by_key[edge["to_key"]].id,
                    edge_type=edge["edge_type"],
                    explanation=edge["explanation"],
                )
                for edge in edges
            ],
        )

    def _node_response(self, node: ImpactNode) -> ImpactNodeResponse:
        return ImpactNodeResponse(
            id=node.id,
            node_type=node.node_type,
            entity_id=node.entity_id,
            classification=node.classification,
            label=node.label,
            explanation=node.explanation,
            path=node.path_json,
        )
