from __future__ import annotations

from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.ai.gateway import (
    CONTINUITY_WARNING,
    AIToolGateway,
    ModelGateway,
    build_model_gateway,
    deterministic_embedding,
)
from recall_radar_api.ai.schemas import SopUpload
from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.config import Settings
from recall_radar_api.db.models import (
    AIInvocation,
    AIWorkflowRun,
    AuditEvent,
    Incident,
    IncidentFact,
    RetrievalSnapshot,
    SopChunk,
    SopDocument,
    SopVersion,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.traceability.schemas import ImpactRunRequest
from recall_radar_api.traceability.service import TraceabilityService

GENERIC_SOP = "Verify source evidence, quarantine affected stock, notify only deterministic traceability results, and require authorized human approval before consequential action."


class AIWorkflowService:
    def __init__(
        self, *, session_factory: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        self._sessions = session_factory
        self._settings = settings
        self._models: ModelGateway = build_model_gateway(settings)
        self._tools = AIToolGateway(session_factory=session_factory)

    async def upload_sop(
        self, context: AuthContext, payload: SopUpload, request_id: str
    ) -> SopVersion:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            document = SopDocument(
                id=uuid4(),
                organization_id=context.organization_id,
                title=payload.title,
                locale=payload.locale,
                created_by_user_id=context.user_id,
            )
            version = SopVersion(
                organization_id=context.organization_id,
                sop_document_id=document.id,
                version=1,
                content=payload.content,
                created_by_user_id=context.user_id,
            )
            session.add_all([document, version])
            await session.flush()
            self._chunk(session, context.organization_id, version, payload.content)
            self._audit(session, context, "ai.sop_upload", request_id, document.id)
            return version

    async def start(
        self, context: AuthContext, incident_id: UUID, language: str, request_id: str
    ) -> AIWorkflowRun:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            if await session.scalar(select(Incident.id).where(Incident.id == incident_id)) is None:
                raise DomainError(404, "incident_not_found", "Incident was not found.")
            await self._ensure_generic_sop(session, context)
            facts = list(
                (
                    await session.scalars(
                        select(IncidentFact).where(IncidentFact.incident_id == incident_id)
                    )
                ).all()
            )
            run = AIWorkflowRun(
                id=uuid4(),
                organization_id=context.organization_id,
                incident_id=incident_id,
                initiated_by_user_id=context.user_id,
                status="awaiting_fact_confirmation",
                requested_language=language,
                workflow_version="phase7-v1",
                model_config_json={
                    alias: self._models.model_for(alias)
                    for alias in ("recall-extraction", "recall-reasoning", "recall-drafting", "recall-embedding")
                },
                input_json={
                    "facts": [{"key": fact.fact_key, "value": fact.fact_value} for fact in facts]
                },
                draft_json={
                    "trust": {
                        "mode": "continuity",
                        "warning": CONTINUITY_WARNING,
                        "human_verification_required": True,
                        "high_risk_actions_blocked": True,
                    }
                },
            )
            session.add(run)
            await session.flush()
            self._invocation(session, context.organization_id, run.id, "recall-extraction")
            self._audit(session, context, "ai.workflow_start", request_id, run.id)
            return run

    async def confirm(self, context: AuthContext, run_id: UUID, request_id: str) -> AIWorkflowRun:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            run = await self._run(session, run_id)
            if run.status != "awaiting_fact_confirmation":
                raise DomainError(
                    409, "invalid_workflow_state", "Workflow is not awaiting fact confirmation."
                )
            batch = next(
                (fact["value"] for fact in run.input_json["facts"] if fact["key"] == "batch_code"),
                None,
            )
            if not isinstance(batch, str):
                raise DomainError(
                    422, "missing_batch_fact", "A confirmed batch_code is required before tracing."
                )
            await self._tools.authorize(
                context=context,
                incident_id=run.incident_id,
                tool_name="traceability.run",
                request_id=request_id,
            )
            trace = await TraceabilityService(session_factory=self._sessions).run(
                context=context,
                request=ImpactRunRequest(batch_identifier=batch),
                request_id=request_id,
            )
            chunks = list(
                (
                    await session.scalars(select(SopChunk).order_by(SopChunk.chunk_index).limit(3))
                ).all()
            )
            session.add(
                RetrievalSnapshot(
                    organization_id=context.organization_id,
                    workflow_run_id=run.id,
                    sop_chunk_ids=[str(chunk.id) for chunk in chunks],
                    query_text=f"recall batch {batch}",
                )
            )
            self._invocation(session, context.organization_id, run.id, "recall-reasoning")
            self._invocation(session, context.organization_id, run.id, "recall-drafting")
            run.draft_json = {
                "english": f"Draft: quarantine batch {batch}; notify {len(trace.nodes)} traceability records; collect evidence. Human approval is required.",
                "hindi": f"मसौदा: बैच {batch} को अलग रखें; प्रभावित स्थानों को सूचित करें; मानव अनुमोदन आवश्यक है।",
                "citations": [
                    {"sop_chunk_id": str(chunk.id), "text": chunk.content} for chunk in chunks
                ],
                "impact_run_id": str(trace.id),
                "high_risk_actions_blocked": True,
                "trust": {
                    "mode": "continuity",
                    "warning": CONTINUITY_WARNING,
                    "human_verification_required": True,
                    "high_risk_actions_blocked": True,
                },
            }
            run.status = "awaiting_plan_approval"
            self._audit(session, context, "ai.workflow_draft", request_id, run.id)
            return run

    async def approve(self, context: AuthContext, run_id: UUID, request_id: str) -> AIWorkflowRun:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            run = await self._run(session, run_id)
            if run.status != "awaiting_plan_approval":
                raise DomainError(
                    409, "invalid_workflow_state", "Workflow is not awaiting plan approval."
                )
            run.status = "approved_draft"
            self._audit(session, context, "ai.workflow_approved", request_id, run.id)
            return run

    async def get(self, context: AuthContext, run_id: UUID) -> AIWorkflowRun:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            return await self._run(session, run_id)

    async def _ensure_generic_sop(self, session: AsyncSession, context: AuthContext) -> None:
        if await session.scalar(select(SopDocument.id).limit(1)):
            return
        document = SopDocument(
            id=uuid4(),
            organization_id=context.organization_id,
            title="Generic recall response SOP",
            locale="en-IN",
            created_by_user_id=context.user_id,
        )
        version = SopVersion(
            organization_id=context.organization_id,
            sop_document_id=document.id,
            version=1,
            content=GENERIC_SOP,
            created_by_user_id=context.user_id,
        )
        session.add_all([document, version])
        await session.flush()
        self._chunk(session, context.organization_id, version, GENERIC_SOP)

    @staticmethod
    def _chunk(
        session: AsyncSession, organization_id: UUID, version: SopVersion, content: str
    ) -> None:
        for index, value in enumerate([content[i : i + 800] for i in range(0, len(content), 800)]):
            session.add(
                SopChunk(
                    organization_id=organization_id,
                    sop_version_id=version.id,
                    chunk_index=index,
                    content=value,
                    # Existing pgvector is 384 dimensions. Real embeddings are benchmarked
                    # separately until an explicit migration decision is made.
                    embedding=deterministic_embedding(value),
                )
            )

    async def _run(self, session: AsyncSession, run_id: UUID) -> AIWorkflowRun:
        run = await session.scalar(select(AIWorkflowRun).where(AIWorkflowRun.id == run_id))
        if run is None:
            raise DomainError(404, "workflow_not_found", "Workflow was not found.")
        return run

    def _invocation(
        self, session: AsyncSession, organization_id: UUID, run_id: UUID, alias: str
    ) -> None:
        fallback = (
            "primary model unresolved; local Ollama continuity mode"
            if self._settings.ai_primary_model is None
            else None
        )
        session.add(
            AIInvocation(
                organization_id=organization_id,
                workflow_run_id=run_id,
                alias=alias,
                model_name=self._models.model_for(alias),
                status="continuity" if fallback else "primary",
                fallback_reason=fallback,
                prompt_version="phase7-draft-v1",
                schema_version="phase7-schema-v1",
            )
        )

    @staticmethod
    def _audit(
        session: AsyncSession, context: AuthContext, event: str, request_id: str, target: UUID
    ) -> None:
        session.add(
            AuditEvent(
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type=event,
                outcome="success",
                target_type="ai_workflow",
                target_id=str(target),
                request_id=request_id,
                metadata_json={},
            )
        )


def build_phase7_graph() -> object:
    graph = StateGraph(dict)  # type: ignore[type-var]
    stages = (
        "ingest",
        "extract",
        "validate",
        "confirm",
        "trace",
        "retrieve",
        "draft",
        "approve",
        "monitor",
        "report",
    )
    for stage in stages:
        graph.add_node(stage, lambda state: state)
    graph.add_edge(START, "ingest")
    for earlier, later in zip(stages, stages[1:], strict=True):
        graph.add_edge(earlier, later)
    graph.add_edge("report", END)
    return graph
