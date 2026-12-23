from __future__ import annotations

import base64
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.db.models import (
    Approval,
    AuditEvent,
    Escalation,
    Incident,
    IncidentFact,
    IncidentReport,
    IncidentSource,
    OrganizationIncidentPolicy,
    OrganizationMembership,
    ResponsePlan,
    ResponsePlanVersion,
    Role,
    Task,
    TaskAssignment,
    TaskEvidence,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.incidents.schemas import (
    ApprovalCreate,
    EvidenceCreate,
    FactCreate,
    IncidentCreate,
    PlanCreate,
    PolicyUpdate,
    TaskCreate,
)
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key


class IncidentService:
    def __init__(
        self, *, session_factory: async_sessionmaker[AsyncSession], storage: TenantObjectStorage
    ) -> None:
        self._sessions = session_factory
        self._storage = storage

    async def create(self, context: AuthContext, data: IncidentCreate, request_id: str) -> Incident:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = Incident(
                id=uuid4(),
                organization_id=context.organization_id,
                created_by_user_id=context.user_id,
                title=data.title,
                severity=data.severity,
            )
            session.add_all(
                [
                    incident,
                    IncidentSource(
                        organization_id=context.organization_id,
                        incident_id=incident.id,
                        source_type="manual",
                        source_text=data.source_text,
                    ),
                ]
            )
            self._audit(session, context, "incident.create", request_id, incident.id)
            await session.flush()
            return incident

    async def add_fact(
        self, context: AuthContext, incident_id: UUID, data: FactCreate, request_id: str
    ) -> Incident:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            self._require_state(incident, {"draft", "investigating"})
            fact = IncidentFact(
                id=uuid4(),
                organization_id=context.organization_id,
                incident_id=incident.id,
                fact_key=data.fact_key,
                fact_value=data.fact_value,
                is_confirmed=True,
                confirmed_by_user_id=context.user_id,
            )
            session.add(fact)
            await session.flush()
            if data.evidence_note:
                from recall_radar_api.db.models import FactEvidence

                session.add(
                    FactEvidence(
                        organization_id=context.organization_id,
                        incident_fact_id=fact.id,
                        evidence_type="manual",
                        note=data.evidence_note,
                    )
                )
            incident.state = "investigating"
            self._audit(session, context, "incident.fact_confirm", request_id, incident.id)
            return incident

    async def attach_impact(
        self, context: AuthContext, incident_id: UUID, impact_run_id: UUID, request_id: str
    ) -> Incident:
        from recall_radar_api.db.models import ImpactRun

        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            impact = await session.scalar(
                select(ImpactRun).where(
                    ImpactRun.id == impact_run_id,
                    ImpactRun.organization_id == context.organization_id,
                )
            )
            if impact is None:
                raise DomainError(404, "impact_run_not_found", "The impact run was not found.")
            incident.impact_run_id = impact.id
            self._audit(session, context, "incident.impact_attach", request_id, incident.id)
            return incident

    async def plan(
        self, context: AuthContext, incident_id: UUID, data: PlanCreate, request_id: str
    ) -> tuple[Incident, ResponsePlanVersion]:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            self._require_state(incident, {"investigating"})
            plan = ResponsePlan(
                id=uuid4(),
                organization_id=context.organization_id,
                incident_id=incident.id,
                created_by_user_id=context.user_id,
                status="pending_approval",
            )
            version = ResponsePlanVersion(
                organization_id=context.organization_id,
                response_plan_id=plan.id,
                version=1,
                body_json=data.body,
                created_by_user_id=context.user_id,
            )
            session.add_all([plan, version])
            incident.state = "plan_pending_approval"
            self._audit(session, context, "incident.plan_submit", request_id, incident.id)
            await session.flush()
            return incident, version

    async def approve(
        self,
        context: AuthContext,
        incident_id: UUID,
        version_id: UUID,
        data: ApprovalCreate,
        request_id: str,
    ) -> Incident:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            self._require_state(incident, {"plan_pending_approval"})
            version = await session.scalar(
                select(ResponsePlanVersion).where(
                    ResponsePlanVersion.id == version_id,
                    ResponsePlanVersion.organization_id == context.organization_id,
                )
            )
            if version is None:
                raise DomainError(
                    404, "plan_version_not_found", "The response-plan version was not found."
                )
            session.add(
                Approval(
                    organization_id=context.organization_id,
                    incident_id=incident.id,
                    response_plan_version_id=version.id,
                    actor_user_id=context.user_id,
                    decision=data.decision,
                    reason=data.reason,
                )
            )
            incident.state = "executing" if data.decision == "approve" else "investigating"
            self._audit(session, context, f"incident.plan_{data.decision}", request_id, incident.id)
            return incident

    async def assign_task(
        self, context: AuthContext, incident_id: UUID, data: TaskCreate, request_id: str
    ) -> Task:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            self._require_state(incident, {"executing"})
            assignee_role = await session.scalar(
                select(Role.key)
                .join(OrganizationMembership, OrganizationMembership.role_id == Role.id)
                .where(
                    OrganizationMembership.organization_id == context.organization_id,
                    OrganizationMembership.user_id == data.assignee_user_id,
                    OrganizationMembership.status == "active",
                )
            )
            if assignee_role != "outlet_manager":
                raise DomainError(
                    422,
                    "invalid_assignee",
                    "Tasks in this phase must be assigned to an active outlet manager.",
                )
            task = Task(
                id=uuid4(),
                organization_id=context.organization_id,
                incident_id=incident.id,
                response_plan_version_id=data.response_plan_version_id,
                location_id=data.location_id,
                title=data.title,
                due_at=data.due_at,
            )
            session.add_all(
                [
                    task,
                    TaskAssignment(
                        organization_id=context.organization_id,
                        task_id=task.id,
                        user_id=data.assignee_user_id,
                    ),
                ]
            )
            self._audit(session, context, "incident.task_assign", request_id, task.id)
            await session.flush()
            return task

    async def acknowledge(
        self, context: AuthContext, task_id: UUID, complete: bool, request_id: str
    ) -> Task:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            task = await self._task(session, context.organization_id, task_id)
            assignment = await session.scalar(
                select(TaskAssignment).where(
                    TaskAssignment.task_id == task.id, TaskAssignment.user_id == context.user_id
                )
            )
            if assignment is None:
                raise DomainError(403, "task_not_assigned", "This task is not assigned to you.")
            assignment.acknowledged_at = assignment.acknowledged_at or datetime.now(UTC)
            task.status = "completed" if complete else "acknowledged"
            if complete:
                await session.flush()
                remaining = await session.scalar(
                    select(Task.id)
                    .where(Task.incident_id == task.incident_id, Task.status != "completed")
                    .limit(1)
                )
                if remaining is None:
                    incident = await self._incident(
                        session, context.organization_id, task.incident_id
                    )
                    incident.state = "contained"
            self._audit(
                session,
                context,
                "incident.task_complete" if complete else "incident.task_acknowledge",
                request_id,
                task.id,
            )
            return task

    async def evidence(
        self, context: AuthContext, task_id: UUID, data: EvidenceCreate, request_id: str
    ) -> TaskEvidence:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            task = await self._task(session, context.organization_id, task_id)
            assigned = await session.scalar(
                select(TaskAssignment.id).where(
                    TaskAssignment.task_id == task.id, TaskAssignment.user_id == context.user_id
                )
            )
            if assigned is None:
                raise DomainError(403, "task_not_assigned", "This task is not assigned to you.")
            key = None
            if data.content_base64:
                try:
                    payload = base64.b64decode(data.content_base64, validate=True)
                except ValueError as error:
                    raise DomainError(
                        422, "invalid_evidence", "Evidence must be valid base64."
                    ) from error
                key = build_tenant_object_key(
                    context.organization_id,
                    f"incidents/{task.incident_id}/tasks/{task.id}/evidence/{uuid4()}",
                )
                self._storage.put_bytes(key, payload, data.content_type)
            evidence = TaskEvidence(
                organization_id=context.organization_id,
                task_id=task.id,
                uploaded_by_user_id=context.user_id,
                object_key=key,
                quantity=data.quantity,
                comment=data.comment,
            )
            session.add(evidence)
            self._audit(session, context, "incident.task_evidence", request_id, evidence.id)
            return evidence

    async def evaluate_escalations(
        self, context: AuthContext, incident_id: UUID, request_id: str
    ) -> int:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            await self._incident(session, context.organization_id, incident_id)
            policy = await self._policy(session, context.organization_id)
            tasks = list(
                await session.scalars(
                    select(Task).where(Task.incident_id == incident_id, Task.status != "completed")
                )
            )
            created = 0
            now = datetime.now(UTC)
            for task in tasks:
                minutes = int((now - task.due_at).total_seconds() // 60)
                for level, threshold in enumerate(policy.escalation_threshold_minutes, start=1):
                    if (
                        minutes >= threshold
                        and await session.scalar(
                            select(Escalation.id).where(
                                Escalation.task_id == task.id, Escalation.level == level
                            )
                        )
                        is None
                    ):
                        session.add(
                            Escalation(
                                organization_id=context.organization_id,
                                task_id=task.id,
                                level=level,
                                reason=f"Task overdue by {minutes} minutes; policy threshold {threshold}.",
                            )
                        )
                        created += 1
            self._audit(session, context, "incident.escalation_evaluate", request_id, incident_id)
            return created

    async def report(
        self, context: AuthContext, incident_id: UUID, request_id: str
    ) -> IncidentReport:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            tasks = list(await session.scalars(select(Task).where(Task.incident_id == incident.id)))
            report = IncidentReport(
                organization_id=context.organization_id,
                incident_id=incident.id,
                generated_by_user_id=context.user_id,
                is_final=incident.state == "closed",
                content_json={
                    "incident_id": str(incident.id),
                    "state": incident.state,
                    "tasks": [{"id": str(task.id), "status": task.status} for task in tasks],
                },
            )
            session.add(report)
            self._audit(session, context, "incident.report_generate", request_id, report.id)
            return report

    async def close(self, context: AuthContext, incident_id: UUID, request_id: str) -> Incident:
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await self._incident(session, context.organization_id, incident_id)
            self._require_state(incident, {"contained"})
            incident.state = "closed"
            self._audit(session, context, "incident.close", request_id, incident.id)
            return incident

    async def update_policy(
        self, context: AuthContext, data: PolicyUpdate, request_id: str
    ) -> OrganizationIncidentPolicy:
        if data.escalation_threshold_minutes != sorted(
            set(data.escalation_threshold_minutes)
        ) or any(value <= 0 for value in data.escalation_threshold_minutes):
            raise DomainError(
                422, "invalid_thresholds", "Thresholds must be unique positive ascending minutes."
            )
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            policy = await self._policy(session, context.organization_id)
            policy.escalation_threshold_minutes = data.escalation_threshold_minutes
            self._audit(
                session, context, "incident.policy_update", request_id, context.organization_id
            )
            return policy

    async def _policy(self, session: AsyncSession, org: UUID) -> OrganizationIncidentPolicy:
        policy = await session.get(OrganizationIncidentPolicy, org)
        if policy is None:
            policy = OrganizationIncidentPolicy(
                organization_id=org, escalation_threshold_minutes=[30, 60, 90]
            )
            session.add(policy)
            await session.flush()
        return policy

    async def _incident(self, session: AsyncSession, org: UUID, incident_id: UUID) -> Incident:
        incident = await session.scalar(
            select(Incident).where(Incident.id == incident_id, Incident.organization_id == org)
        )
        if incident is None:
            raise DomainError(404, "incident_not_found", "The incident was not found.")
        return incident

    async def _task(self, session: AsyncSession, org: UUID, task_id: UUID) -> Task:
        task = await session.scalar(
            select(Task).where(Task.id == task_id, Task.organization_id == org)
        )
        if task is None:
            raise DomainError(404, "task_not_found", "The task was not found.")
        return task

    def _require_state(self, incident: Incident, allowed: set[str]) -> None:
        if incident.state not in allowed:
            raise DomainError(
                409, "invalid_transition", f"Incident cannot move from {incident.state}."
            )

    def _audit(
        self, session: AsyncSession, context: AuthContext, event: str, request_id: str, target: UUID
    ) -> None:
        session.add(
            AuditEvent(
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type=event,
                outcome="success",
                target_type="incident_workflow",
                target_id=str(target),
                request_id=request_id,
                metadata_json={},
            )
        )
