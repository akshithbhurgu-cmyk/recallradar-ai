"""HTTP adapters for the deterministic Phase 4 traceability engine."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.service import AuthContext, AuthService, DomainError
from recall_radar_api.traceability.schemas import ImpactRunRequest, ImpactRunResponse
from recall_radar_api.traceability.service import TraceabilityService

router = APIRouter(prefix="/traceability", tags=["traceability"])


def get_traceability_service(request: Request) -> TraceabilityService:
    return TraceabilityService(session_factory=request.app.state.session_factory)


@router.post("/runs", response_model=ImpactRunResponse, status_code=201)
async def run_impact_analysis(
    payload: ImpactRunRequest,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    traceability: TraceabilityService = Depends(get_traceability_service),
) -> ImpactRunResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="traceability:read"
    )
    return await traceability.run(
        context=context, request=payload, request_id=request.state.request_id
    )


@router.get("/runs/{impact_run_id}", response_model=ImpactRunResponse)
async def get_impact_analysis(
    impact_run_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    traceability: TraceabilityService = Depends(get_traceability_service),
) -> ImpactRunResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="traceability:read"
    )
    try:
        return await traceability.get(context=context, impact_run_id=impact_run_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
