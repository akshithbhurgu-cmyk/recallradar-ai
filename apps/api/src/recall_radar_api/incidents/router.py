from uuid import UUID

from fastapi import APIRouter, Depends, Request

from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.service import AuthContext, AuthService
from recall_radar_api.incidents.schemas import (
    ApprovalCreate,
    EvidenceCreate,
    FactCreate,
    IncidentCreate,
    IncidentResponse,
    PlanCreate,
    PolicyUpdate,
    ReportResponse,
    TaskCreate,
)
from recall_radar_api.incidents.service import IncidentService
from recall_radar_api.storage import TenantObjectStorage

router = APIRouter(prefix="/incidents", tags=["incidents"])


def get_service(request: Request) -> IncidentService:
    return IncidentService(
        session_factory=request.app.state.session_factory,
        storage=TenantObjectStorage(request.app.state.settings),
    )


async def permission(request: Request, auth: AuthService, context: AuthContext, value: str) -> None:
    await enforce_permission(request=request, service=auth, context=context, permission=value)


def response(incident: object) -> IncidentResponse:
    return IncidentResponse.model_validate(incident, from_attributes=True)


@router.post("", response_model=IncidentResponse, status_code=201)
async def create(
    data: IncidentCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> IncidentResponse:
    await permission(request, auth, context, "incident:create")
    return response(await service.create(context, data, request.state.request_id))


@router.post("/{incident_id}/facts", response_model=IncidentResponse)
async def fact(
    incident_id: UUID,
    data: FactCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> IncidentResponse:
    await permission(request, auth, context, "incident:manage")
    return response(await service.add_fact(context, incident_id, data, request.state.request_id))


@router.post("/{incident_id}/impact/{impact_run_id}", response_model=IncidentResponse)
async def attach_impact(
    incident_id: UUID,
    impact_run_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> IncidentResponse:
    await permission(request, auth, context, "incident:manage")
    await permission(request, auth, context, "traceability:read")
    return response(
        await service.attach_impact(context, incident_id, impact_run_id, request.state.request_id)
    )


@router.post("/{incident_id}/plans")
async def plan(
    incident_id: UUID,
    data: PlanCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, str]:
    await permission(request, auth, context, "incident:manage")
    _, version = await service.plan(context, incident_id, data, request.state.request_id)
    return {"response_plan_version_id": str(version.id)}


@router.post("/{incident_id}/approvals", response_model=IncidentResponse)
async def approve(
    incident_id: UUID,
    version_id: UUID,
    data: ApprovalCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> IncidentResponse:
    await permission(request, auth, context, "incident:approve")
    return response(
        await service.approve(context, incident_id, version_id, data, request.state.request_id)
    )


@router.post("/{incident_id}/tasks")
async def task(
    incident_id: UUID,
    data: TaskCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, str]:
    await permission(request, auth, context, "task:manage")
    created = await service.assign_task(context, incident_id, data, request.state.request_id)
    return {"task_id": str(created.id)}


@router.post("/tasks/{task_id}/acknowledge")
async def acknowledge(
    task_id: UUID,
    request: Request,
    complete: bool = False,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, str]:
    await permission(request, auth, context, "task:complete")
    task = await service.acknowledge(context, task_id, complete, request.state.request_id)
    return {"status": task.status}


@router.post("/tasks/{task_id}/evidence")
async def evidence(
    task_id: UUID,
    data: EvidenceCreate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, str | None]:
    await permission(request, auth, context, "evidence:manage")
    item = await service.evidence(context, task_id, data, request.state.request_id)
    return {"evidence_id": str(item.id), "object_key": item.object_key}


@router.post("/{incident_id}/escalations")
async def escalate(
    incident_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, int]:
    await permission(request, auth, context, "incident:manage")
    return {
        "created": await service.evaluate_escalations(
            context, incident_id, request.state.request_id
        )
    }


@router.post("/{incident_id}/reports", response_model=ReportResponse)
async def report(
    incident_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> ReportResponse:
    await permission(request, auth, context, "report:generate")
    item = await service.report(context, incident_id, request.state.request_id)
    return ReportResponse(id=item.id, is_final=item.is_final, content=item.content_json)


@router.post("/{incident_id}/close", response_model=IncidentResponse)
async def close(
    incident_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> IncidentResponse:
    await permission(request, auth, context, "incident:close")
    return response(await service.close(context, incident_id, request.state.request_id))


@router.put("/policy")
async def policy_update(
    data: PolicyUpdate,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: IncidentService = Depends(get_service),
) -> dict[str, list[int]]:
    await permission(request, auth, context, "organization:manage")
    policy = await service.update_policy(context, data, request.state.request_id)
    return {"escalation_threshold_minutes": policy.escalation_threshold_minutes}
