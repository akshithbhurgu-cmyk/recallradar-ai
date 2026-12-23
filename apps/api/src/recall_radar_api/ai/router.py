from uuid import UUID

from fastapi import APIRouter, Depends, Request

from recall_radar_api.ai.schemas import SopUpload, WorkflowResponse, WorkflowStart
from recall_radar_api.ai.service import AIWorkflowService
from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.service import AuthContext, AuthService
from recall_radar_api.db.models import AIWorkflowRun

router = APIRouter(prefix="/ai", tags=["ai"])


def service(request: Request) -> AIWorkflowService:
    return AIWorkflowService(
        session_factory=request.app.state.session_factory, settings=request.app.state.settings
    )


async def allowed(
    request: Request, auth: AuthService, context: AuthContext, permission: str
) -> None:
    await enforce_permission(request=request, service=auth, context=context, permission=permission)


def response(run: AIWorkflowRun) -> WorkflowResponse:
    return WorkflowResponse(
        id=run.id, incident_id=run.incident_id, status=run.status, draft=run.draft_json
    )


@router.post("/sops")
async def upload_sop(
    payload: SopUpload,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    workflow: AIWorkflowService = Depends(service),
) -> dict[str, str]:
    await allowed(request, auth, context, "incident:manage")
    version = await workflow.upload_sop(context, payload, request.state.request_id)
    return {"sop_version_id": str(version.id)}


@router.post("/workflows", response_model=WorkflowResponse, status_code=201)
async def start(
    payload: WorkflowStart,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    workflow: AIWorkflowService = Depends(service),
) -> WorkflowResponse:
    await allowed(request, auth, context, "incident:manage")
    return response(
        await workflow.start(
            context, payload.incident_id, payload.language, request.state.request_id
        )
    )


@router.post("/workflows/{run_id}/confirm", response_model=WorkflowResponse)
async def confirm(
    run_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    workflow: AIWorkflowService = Depends(service),
) -> WorkflowResponse:
    await allowed(request, auth, context, "incident:manage")
    await allowed(request, auth, context, "traceability:read")
    return response(await workflow.confirm(context, run_id, request.state.request_id))


@router.post("/workflows/{run_id}/approve", response_model=WorkflowResponse)
async def approve(
    run_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    workflow: AIWorkflowService = Depends(service),
) -> WorkflowResponse:
    await allowed(request, auth, context, "incident:approve")
    return response(await workflow.approve(context, run_id, request.state.request_id))


@router.get("/workflows/{run_id}", response_model=WorkflowResponse)
async def get(
    run_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    workflow: AIWorkflowService = Depends(service),
) -> WorkflowResponse:
    await allowed(request, auth, context, "incident:manage")
    return response(await workflow.get(context, run_id))
