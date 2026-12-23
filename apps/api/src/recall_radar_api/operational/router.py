"""HTTP adapters for Phase 3 operational data workflows."""

from fastapi import APIRouter, Depends, HTTPException, Request

from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.service import AuthContext, AuthService, DomainError
from recall_radar_api.operational.schemas import (
    CsvPreviewRequest,
    ImportJobResponse,
    LocationResponse,
    OperationalOverviewResponse,
)
from recall_radar_api.operational.service import OperationalService

router = APIRouter(prefix="/operational", tags=["operational data"])


def get_operational_service(request: Request) -> OperationalService:
    return OperationalService(session_factory=request.app.state.session_factory)


@router.get("/overview", response_model=OperationalOverviewResponse)
async def overview(
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    operational: OperationalService = Depends(get_operational_service),
) -> OperationalOverviewResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="operational_data:read"
    )
    return OperationalOverviewResponse(counts=await operational.overview(context))


@router.get("/locations", response_model=list[LocationResponse])
async def list_locations(
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    operational: OperationalService = Depends(get_operational_service),
) -> list[LocationResponse]:
    await enforce_permission(
        request=request, service=service, context=context, permission="operational_data:read"
    )
    return [
        LocationResponse.model_validate(location, from_attributes=True)
        for location in await operational.locations(context)
    ]


@router.post("/imports/preview", response_model=ImportJobResponse, status_code=201)
async def preview_import(
    payload: CsvPreviewRequest,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    operational: OperationalService = Depends(get_operational_service),
) -> ImportJobResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="operational_data:manage"
    )
    try:
        return await operational.preview_import(
            context=context,
            resource_type=payload.resource_type,
            csv_content=payload.csv_content,
            idempotency_key=payload.idempotency_key,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


@router.post("/imports/{import_job_id}/commit", response_model=ImportJobResponse)
async def commit_import(
    import_job_id: str,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
    operational: OperationalService = Depends(get_operational_service),
) -> ImportJobResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="operational_data:manage"
    )
    try:
        from uuid import UUID

        return await operational.commit_import(
            context=context, import_job_id=UUID(import_job_id), request_id=request.state.request_id
        )
    except (DomainError, ValueError) as error:
        status_code = error.status_code if isinstance(error, DomainError) else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from error
