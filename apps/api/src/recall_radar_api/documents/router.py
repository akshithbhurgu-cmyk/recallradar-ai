from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.service import AuthContext, AuthService
from recall_radar_api.db.models import Document, DocumentProcessingRun
from recall_radar_api.documents.schemas import (
    DocumentResponse,
    DocumentUpload,
    FactCandidate,
    FactCorrection,
    RunResponse,
)
from recall_radar_api.documents.service import DocumentService
from recall_radar_api.storage import TenantObjectStorage

router = APIRouter(prefix="/documents", tags=["documents"])


def get_service(request: Request) -> DocumentService:
    return DocumentService(
        request.app.state.session_factory,
        TenantObjectStorage(request.app.state.settings),
        request.app.state.settings,
    )


async def managed(request: Request, auth: AuthService, context: AuthContext) -> None:
    await enforce_permission(
        request=request, service=auth, context=context, permission="incident:manage"
    )


def response(
    document: Document, runs: Sequence[DocumentProcessingRun] | None = None
) -> DocumentResponse:
    runs = runs or []
    return DocumentResponse(
        id=document.id,
        incident_id=document.incident_id,
        file_name=document.file_name,
        status=document.status,
        sha256=document.sha256,
        runs=[
            RunResponse(
                id=run.id,
                attempt=run.attempt,
                status=run.status,
                extractor=run.extractor,
                ocr_provider=run.ocr_provider,
                facts=[FactCandidate.model_validate(fact) for fact in run.facts_json],
                error_message=run.error_message,
            )
            for run in runs
        ],
    )


@router.post("", response_model=DocumentResponse, status_code=201)
async def upload(
    data: DocumentUpload,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    await managed(request, auth, context)
    return response(await service.upload(context, data, request.state.request_id))


@router.get("/{document_id}", response_model=DocumentResponse)
async def get(
    document_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    await managed(request, auth, context)
    document, runs = await service.get(context, document_id)
    return response(document, runs)


@router.post("/{document_id}/process", response_model=DocumentResponse)
async def process(
    document_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    await managed(request, auth, context)
    document, run = await service.process(context, document_id, request.state.request_id)
    return response(document, [run])


@router.post("/{document_id}/facts")
async def correct(
    document_id: UUID,
    data: FactCorrection,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    auth: AuthService = Depends(get_auth_service),
    service: DocumentService = Depends(get_service),
) -> dict[str, str]:
    await managed(request, auth, context)
    fact = await service.correct(context, document_id, data, request.state.request_id)
    return {"incident_fact_id": str(fact.id)}
