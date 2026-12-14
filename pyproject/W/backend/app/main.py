"""FastAPI application entry point for BriefReady."""

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from fastapi.exceptions import RequestValidationError

from app.config import Settings, get_settings
from app.auth import VerifiedUser, get_verified_user
from app.schemas import (
    AnalysisRunRecord,
    AnalyzeRequest,
    AnalyzeResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationMessageCreate,
    ConversationRecord,
    ConversationSummary,
    ConversationTurnResponse,
    ConversationUpdate,
    ErrorResponse,
    FeedbackCreate,
    FeedbackRecord,
    FeedbackStatusUpdate,
    AIProviderHealth,
    HealthResponse,
    ProjectCreate,
    ProjectRecord,
    ProjectUpdate,
    ProjectStorageHealth,
    ReadinessResponse,
    StorageHealth,
    PlanCreate,
    PlanRecord,
    PlanMilestone,
    PlanTask,
    PlanSection,
    SuggestionDecisionRequest,
)
from app.intelligence.interaction_contracts import (
    E2ConversationCreateRequest,
    E2ConversationPage,
    E2ConversationRecord,
    E2DocumentBlockPage,
    E2DocumentCompletionResponse,
    E2DocumentPage,
    E2DocumentRecord,
    E2DocumentUploadRequest,
    E2DocumentUploadResponse,
    E2MemoryCreateRequest,
    E2MemoryPage,
    E2MemoryRecord,
    E2MessagePage,
    E2MessageRecord,
    E2MessageSubmissionResponse,
    E2MessageSubmitRequest,
    E2ResearchCreateRequest,
    E2ResearchPage,
    E2ResearchRecord,
    E2TaskEventPage,
    E2TaskPage,
    E2TaskRecord,
    E2TaskSubmitRequest,
    E2TaskSubmissionResponse,
    E2UsageStatus,
)
from app.services.ai_provider import (
    AIProviderError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
    get_ai_provider,
)
from app.services.brief_builder import build_analysis, build_analysis_from_ai
from app.services.discovery import build_discovery_update
from app.storage import (
    MemoryFeedbackRepository,
    StorageUnavailable,
    create_feedback_repository,
)
from app.supabase_storage import (
    ConversationConflict,
    ConversationNotFound,
    E2IdempotencyConflict,
    E2InteractionInvalidRequest,
    E2PaidExecutionDisabled,
    E2ProposalConflict,
    E2RateLimited,
    E2ResourceNotFound,
    E2StateVersionConflict,
    E2TaskConflict,
    SupabaseRepository,
    SupabaseInvalidRequest,
    SupabaseTokenRejected,
    SupabaseUnavailable,
    PlanConflict,
    PlanNotFound,
)
from app.intelligence.api_contracts import (
    E2ErrorResponse,
    E2ProjectCreateRequest,
    ProjectPage,
    ProposalCreateRequest,
    ProposalDecisionRequest,
    ProposalDecisionResponse,
    ProposalPage,
    ProposalResource,
    StateChangePage,
    StatePatchRequest,
)
from app.intelligence.state import ProjectStateView, StatePatch, StatePatchProposal
from app.intelligence.state_engine import (
    StateOperationConflict,
    StateVersionConflict,
    apply_state_patch,
)

logger = logging.getLogger("briefready")
HEALTH_CHECK_TIMEOUT_SECONDS = 2.5

app = FastAPI(title="BriefReady API", version="1.0.0")
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=r"https://[a-zA-Z0-9-]+\.pages\.dev",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key"],
    expose_headers=["X-Analysis-Source"],
)

feedback_repository = create_feedback_repository(settings)


def get_supabase_repository(
    app_settings: Settings = Depends(get_settings),
) -> SupabaseRepository:
    """Create a repository without retaining any request-specific JWT."""
    try:
        return SupabaseRepository(app_settings)
    except SupabaseUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _supabase_http_error(exc: SupabaseUnavailable | SupabaseTokenRejected) -> HTTPException:
    if isinstance(exc, SupabaseTokenRejected):
        return HTTPException(
            status_code=401,
            detail="The authenticated database request was rejected.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return HTTPException(status_code=503, detail="Project storage is unavailable.")


def _analysis_http_error(exc: AIProviderError) -> HTTPException:
    if isinstance(exc, AIProviderRateLimitError):
        headers = (
            {"Retry-After": exc.retry_after}
            if exc.retry_after and exc.retry_after.isdigit()
            else None
        )
        return HTTPException(
            status_code=429,
            detail="The AI provider rate limit was reached.",
            headers=headers,
        )
    if isinstance(exc, AIProviderTimeoutError):
        return HTTPException(status_code=504, detail="The AI provider request timed out.")
    if isinstance(exc, AIProviderUpstreamError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=503, detail=str(exc))


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Return a consistent structured error body for HTTP exceptions."""
    detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(error="http_error", detail=detail).model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError) -> JSONResponse:
    """Map internal schema validation failures to a structured 422 response."""
    return JSONResponse(
        status_code=422,
        content={
            "error": "validation_error",
            "detail": json.dumps(exc.errors(include_url=False), default=str),
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return schema/request errors using the API's structured error envelope."""
    return JSONResponse(
        status_code=422,
        content={
            "error": "validation_error",
            "detail": json.dumps(exc.errors(), default=str),
        },
    )


async def _analyze(request: AnalyzeRequest) -> tuple[AnalyzeResponse, str]:
    """Run the selected analysis path and return its explicit source label."""
    provider = get_ai_provider(settings)
    draft = await provider.analyze(request.original_text, request.preset)
    if provider.name == "adaption":
        if draft is None:
            raise AIProviderUpstreamError(
                "The Adaption provider did not return an analysis draft."
            )
        return (
            build_analysis_from_ai(request.original_text, request.preset, draft),
            "adaption",
        )
    return build_analysis(request.original_text, request.preset), "deterministic_fallback"


def _configured_analysis_source() -> str:
    """Label the selected source before an SSE analysis starts."""
    provider_name = settings.ai_provider.strip().lower()
    if provider_name in {"mock", "fallback", "deterministic"}:
        return "deterministic_fallback"
    if provider_name == "adaption":
        return "adaption"
    return "unknown"


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Report process liveness and independent subsystem status."""
    try:
        provider = get_ai_provider(settings)
        provider_name = provider.name
        provider_configured = provider.configured
    except AIProviderError:
        provider_name = settings.ai_provider.strip().lower()
        provider_configured = False

    feedback_status = await _feedback_storage_health()
    feedback_mode = feedback_status.mode
    database_status = (
        feedback_mode
        if feedback_status.available
        else "unavailable"
    )
    supabase_configured = (
        settings.supabase_url is not None and settings.supabase_anon_key is not None
    )
    project_status = _project_storage_status(
        configured=supabase_configured,
        available=None,
        checked=False,
    )
    provider_mode = (
        "mock"
        if provider_name == "mock"
        else "live"
        if provider_name == "adaption"
        else "unsupported"
    )
    live_provider_configured = provider_mode == "live" and provider_configured
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        database=database_status,
        provider=provider_name,
        provider_configured=provider_configured,
        process_status="healthy",
        feedback_storage=feedback_status,
        project_storage=project_status,
        ai_provider=AIProviderHealth(
            selected=provider_name,
            configured=provider_configured,
            mode=provider_mode,
            availability="not_checked",
            conversations_supported=live_provider_configured,
            plans_supported=live_provider_configured,
        ),
    )


@app.get("/ready", response_model=ReadinessResponse)
async def readiness(response: Response) -> ReadinessResponse:
    """Report Supabase PostgREST storage reachability only."""
    supabase_configured = (
        settings.supabase_url is not None and settings.supabase_anon_key is not None
    )
    if not supabase_configured:
        project_status = _project_storage_status(
            configured=False,
            available=False,
            checked=True,
        )
    else:
        try:
            repository = SupabaseRepository(settings)
            await asyncio.wait_for(
                repository.check_connectivity(),
                timeout=HEALTH_CHECK_TIMEOUT_SECONDS,
            )
            project_status = _project_storage_status(
                configured=True,
                available=True,
                checked=True,
            )
        except (SupabaseUnavailable, TimeoutError) as exc:
            logger.warning(
                "Project storage readiness check failed (%s).",
                type(exc).__name__,
            )
            project_status = _project_storage_status(
                configured=True,
                available=False,
                checked=True,
            )

    is_reachable = project_status.available is True
    if not is_reachable:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if is_reachable else "not_ready",
        scope="supabase_storage_reachability",
        project_storage=project_status,
        migrations="not_checked",
        unverified_checks=[
            "database_migrations",
            "required_tables",
            "required_rpcs",
            "rls_policies",
            "supabase_auth_jwks",
            "live_ai_provider",
        ],
    )


async def _feedback_storage_health() -> StorageHealth:
    """Check configured feedback storage within a short, bounded interval."""
    mode = feedback_repository.backend
    try:
        available = await asyncio.wait_for(
            asyncio.to_thread(feedback_repository.check),
            timeout=HEALTH_CHECK_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        available = False
        logger.warning("Feedback storage health check timed out.")
    except Exception as exc:
        available = False
        logger.warning(
            "Feedback storage health check failed (%s).",
            type(exc).__name__,
        )
    return StorageHealth(
        mode=mode,
        configured=mode != "memory",
        available=available,
        status="available" if available else "unavailable",
    )


def _project_storage_status(
    *,
    configured: bool,
    available: bool | None,
    checked: bool,
) -> ProjectStorageHealth:
    """Build a safe Supabase status without exposing configuration values."""
    if not configured:
        status_name = "not_configured"
        mode = "unconfigured"
    elif not checked:
        status_name = "not_checked"
        mode = "supabase"
    else:
        status_name = "available" if available else "unavailable"
        mode = "supabase"
    return ProjectStorageHealth(
        mode=mode,
        configured=configured,
        available=available,
        status=status_name,
        schema_status="not_checked",
    )


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(
    payload: AnalyzeRequest,
    response: Response,
    _user: VerifiedUser = Depends(get_verified_user),
) -> AnalyzeResponse:
    """Analyze client text and return only quote-verified confirmed details."""
    if len(payload.original_text) > settings.max_request_characters:
        raise HTTPException(
            status_code=422,
            detail=f"original_text must not exceed {settings.max_request_characters} characters.",
        )
    try:
        result, source = await _analyze(payload)
        response.headers["X-Analysis-Source"] = source
        return result
    except AIProviderError as exc:
        if isinstance(exc, AIProviderRateLimitError):
            logger.warning("AI provider rate limit reached.")
        elif isinstance(exc, AIProviderTimeoutError):
            logger.warning("AI provider request timed out.")
        elif isinstance(exc, AIProviderUpstreamError):
            logger.error("AI provider returned an invalid response: %s", exc)
        else:
            logger.warning("AI provider could not analyze request: %s", exc)
        raise _analysis_http_error(exc) from exc


@app.post("/api/analyze/stream")
async def analyze_stream(
    payload: AnalyzeRequest,
    _user: VerifiedUser = Depends(get_verified_user),
) -> StreamingResponse:
    """Stream analysis progress and the final result as Server-Sent Events."""
    if len(payload.original_text) > settings.max_request_characters:
        raise HTTPException(
            status_code=422,
            detail=f"original_text must not exceed {settings.max_request_characters} characters.",
        )

    async def events() -> AsyncIterator[str]:
        source = _configured_analysis_source()
        yield (
            "event: status\ndata: "
            f"{json.dumps({'status': 'started', 'analysis_source': source})}\n\n"
        )
        try:
            result, source = await _analyze(payload)
            yield f"event: result\ndata: {result.model_dump_json()}\n\n"
            yield "event: done\ndata: {\"status\":\"complete\"}\n\n"
        except AIProviderRateLimitError as exc:
            logger.warning("AI provider rate limit reached during streaming analysis.")
            error = ErrorResponse(
                error="provider_rate_limited",
                detail="The AI provider rate limit was reached.",
            )
            yield f"event: error\ndata: {error.model_dump_json()}\n\n"
        except AIProviderTimeoutError:
            logger.warning("AI provider request timed out during streaming analysis.")
            error = ErrorResponse(
                error="provider_timeout",
                detail="The AI provider request timed out.",
            )
            yield f"event: error\ndata: {error.model_dump_json()}\n\n"
        except AIProviderUpstreamError as exc:
            logger.error("AI provider returned an invalid streaming response: %s", exc)
            error = ErrorResponse(error="provider_bad_gateway", detail=str(exc))
            yield f"event: error\ndata: {error.model_dump_json()}\n\n"
        except AIProviderError as exc:
            logger.warning("AI provider failed during streaming analysis: %s", exc)
            error = ErrorResponse(error="provider_unavailable", detail=str(exc))
            yield f"event: error\ndata: {error.model_dump_json()}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post(
    "/api/projects",
    response_model=ProjectRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    payload: ProjectCreate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectRecord:
    """Create a project; Supabase derives owner_id from the caller JWT."""
    try:
        return await repository.create_project(user.access_token, payload)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get("/api/projects", response_model=list[ProjectRecord])
async def list_projects(
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> list[ProjectRecord]:
    """List only projects visible through the caller's Supabase RLS context."""
    try:
        return await repository.list_projects(user.access_token)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get("/api/projects/{project_id}", response_model=ProjectRecord)
async def get_project(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectRecord:
    """Read an owned project; RLS-hidden projects are returned as not found."""
    try:
        record = await repository.get_project(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return record


@app.patch("/api/projects/{project_id}", response_model=ProjectRecord)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectRecord:
    """Update an owned project without allowing owner reassignment."""
    try:
        record = await repository.update_project(user.access_token, project_id, payload)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return record


@app.delete("/api/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> Response:
    """Delete an owned project; its analysis runs cascade in the approved schema."""
    try:
        deleted = await repository.delete_project(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Project not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/api/projects/{project_id}/analysis-runs",
    response_model=AnalysisRunRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_analysis_run(
    project_id: UUID,
    payload: AnalyzeRequest,
    response: Response,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> AnalysisRunRecord:
    """Analyze and persist a result only after verifying project ownership."""
    if len(payload.original_text) > settings.max_request_characters:
        raise HTTPException(
            status_code=422,
            detail=f"original_text must not exceed {settings.max_request_characters} characters.",
        )
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        result, source = await _analyze(payload)
        saved = await repository.create_analysis_run(
            user.access_token,
            project_id,
            payload,
            result,
        )
        if saved.project_id != project_id:
            raise SupabaseUnavailable("Supabase returned an analysis for another project.")
        response.headers["X-Analysis-Source"] = source
        return saved
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    except AIProviderError as exc:
        raise _analysis_http_error(exc) from exc


@app.get(
    "/api/projects/{project_id}/analysis-runs",
    response_model=list[AnalysisRunRecord],
)
async def list_analysis_runs(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> list[AnalysisRunRecord]:
    """List analysis history only after checking project visibility."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return await repository.list_analysis_runs(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get(
    "/api/projects/{project_id}/analysis-runs/{run_id}",
    response_model=AnalysisRunRecord,
)
async def get_analysis_run(
    project_id: UUID,
    run_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> AnalysisRunRecord:
    """Read an analysis run constrained to an owned project."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        record = await repository.get_analysis_run(
            user.access_token,
            project_id,
            run_id,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return record


@app.post(
    "/api/projects/{project_id}/conversations",
    response_model=ConversationRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    project_id: UUID,
    payload: ConversationCreate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ConversationRecord:
    """Create an empty conversation under a project owned by the caller."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return await repository.create_conversation(
            user.access_token,
            project_id,
            payload,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get(
    "/api/projects/{project_id}/conversations",
    response_model=list[ConversationSummary],
)
async def list_conversations(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> list[ConversationSummary]:
    """List conversations only when the project is visible to the caller."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return await repository.list_conversations(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get(
    "/api/projects/{project_id}/conversations/{conversation_id}",
    response_model=ConversationDetail,
)
async def get_conversation(
    project_id: UUID,
    conversation_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ConversationDetail:
    """Restore a conversation, its ordered messages, and its current state."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        detail = await repository.get_conversation(
            user.access_token,
            project_id,
            conversation_id,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if detail is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return detail


@app.patch(
    "/api/projects/{project_id}/conversations/{conversation_id}",
    response_model=ConversationRecord,
)
async def update_conversation(
    project_id: UUID,
    conversation_id: UUID,
    payload: ConversationUpdate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ConversationRecord:
    """Rename or archive an owned project conversation."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        record = await repository.update_conversation(
            user.access_token,
            project_id,
            conversation_id,
            payload,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return record


@app.post(
    "/api/projects/{project_id}/conversations/{conversation_id}/messages",
    response_model=ConversationTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_conversation_message(
    project_id: UUID,
    conversation_id: UUID,
    payload: ConversationMessageCreate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ConversationTurnResponse:
    """Run one real AI turn and atomically save both messages and its state."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        detail = await repository.get_conversation(
            user.access_token,
            project_id,
            conversation_id,
        )
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        prior_user_message = next(
            (
                message
                for message in detail.messages
                if message.role == "user"
                and message.client_request_id == payload.client_request_id
            ),
            None,
        )
        if prior_user_message is not None:
            if prior_user_message.content != payload.content:
                raise HTTPException(
                    status_code=409,
                    detail="This request ID was already used for a different message.",
                )
            prior_assistant_message = next(
                (
                    message
                    for message in detail.messages
                    if message.role == "assistant"
                    and message.client_request_id == payload.client_request_id
                ),
                None,
            )
            if prior_assistant_message is None:
                raise HTTPException(
                    status_code=503,
                    detail="The saved conversation turn is incomplete.",
                )
            return ConversationTurnResponse(
                conversation=detail.conversation,
                user_message=prior_user_message,
                assistant_message=prior_assistant_message,
            )

        if detail.conversation.status != "active":
            raise HTTPException(
                status_code=409,
                detail="Archived conversations cannot receive new messages.",
            )
        if detail.conversation.version != payload.expected_version:
            raise HTTPException(
                status_code=409,
                detail="The conversation changed. Reload and try again.",
            )

        user_message_id = uuid4()
        provider = get_ai_provider(settings)
        if payload.action == "skip_question":
            draft = await provider.continue_discovery(
                project,
                detail,
                user_message_id,
                payload.content,
                "skip_question",
            )
        else:
            draft = await provider.continue_discovery(
                project,
                detail,
                user_message_id,
                payload.content,
            )
        assistant_content, next_state = build_discovery_update(
            detail.conversation.state,
            draft,
            detail.messages,
            project,
            user_message_id,
            payload.content,
            detail.conversation.version + 1,
        )
        conversation, user_message, assistant_message = (
            await repository.append_conversation_turn(
                user.access_token,
                project_id,
                conversation_id,
                payload.client_request_id,
                payload.expected_version,
                user_message_id,
                payload.content,
                assistant_content,
                next_state,
                (
                    draft.conversation_title.strip()
                    if not detail.messages
                    and detail.conversation.title.strip().casefold()
                    in {"new conversation", "new chat"}
                    else None
                ),
            )
        )
        metadata = getattr(draft, "provider_metadata", None)
        if metadata:
            metadata_updater = getattr(
                repository, "update_conversation_message_provider_metadata", None
            )
            if metadata_updater is not None:
                assistant_message = await metadata_updater(
                    user.access_token,
                    conversation.id,
                    assistant_message.id,
                    metadata,
                )
        return ConversationTurnResponse(
            conversation=conversation,
            user_message=user_message,
            assistant_message=assistant_message,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail="Conversation not found.") from exc
    except ConversationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise _analysis_http_error(exc) from exc


@app.patch(
    "/api/projects/{project_id}/conversations/{conversation_id}/suggestions/{suggestion_id}",
    response_model=ConversationRecord,
)
async def decide_conversation_suggestion(
    project_id: UUID,
    conversation_id: UUID,
    suggestion_id: UUID,
    payload: SuggestionDecisionRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ConversationRecord:
    """Persist an explicit approval or rejection of an AI proposal."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return await repository.decide_conversation_suggestion(
            user.access_token,
            project_id,
            conversation_id,
            suggestion_id,
            payload.status,
            payload.expected_version,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail="Suggestion not found.") from exc
    except ConversationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/api/projects/{project_id}/plans",
    response_model=PlanRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_plan(
    project_id: UUID,
    payload: PlanCreate,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> PlanRecord:
    """Create or idempotently return a plan revision from the latest conversation context."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        detail = await repository.get_conversation(
            user.access_token, project_id, payload.conversation_id
        )
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        prior = await repository.get_plan_by_request_id(
            user.access_token, project_id, payload.conversation_id,
            payload.client_request_id,
        )
        if prior is not None:
            if prior.conversation_version != payload.expected_conversation_version:
                raise HTTPException(status_code=409, detail="The plan request context differs.")
            return prior

        if detail.conversation.version != payload.expected_conversation_version:
            raise HTTPException(status_code=409, detail="The conversation context changed. Reload and try again.")

        if (
            detail.conversation.state.readiness != "ready"
            and not payload.allow_provisional
        ):
            raise HTTPException(
                status_code=409,
                detail="Discovery is incomplete. Explicitly request a provisional plan to continue.",
            )

        provider = get_ai_provider(settings)
        draft, metadata = await provider.generate_plan(
            project, detail, payload.requested_format
        )
        if draft.status == "provisional" and not payload.allow_provisional:
            raise HTTPException(
                status_code=422,
                detail="A provisional plan was generated but allow_provisional is false.",
            )

        if detail.conversation.state.readiness != "ready":
            draft.status = "provisional"

        milestones = [
            PlanMilestone(
                id=uuid4(),
                position=index,
                title=item.title,
                description=item.description,
                acceptance_criteria=item.acceptance_criteria,
            )
            for index, item in enumerate(draft.milestones, start=1)
        ]
        tasks = []
        for index, item in enumerate(draft.tasks, start=1):
            if item.milestone_position > len(milestones):
                raise HTTPException(
                    status_code=502,
                    detail="The AI provider returned a task for an unknown milestone.",
                )
            milestone = milestones[item.milestone_position - 1]
            tasks.append(PlanTask(
                id=uuid4(),
                milestone_id=milestone.id,
                position=index,
                title=item.title,
                description=item.description,
                acceptance_criteria=item.acceptance_criteria,
                effort=item.effort,
                evidence_quotes=item.evidence_quotes,
            ))
        plan = PlanRecord(
            id=uuid4(),
            project_id=project_id,
            conversation_id=payload.conversation_id,
            revision=1,
            client_request_id=payload.client_request_id,
            status=draft.status,
            domain=draft.domain,
            output_format=draft.output_format,
            title=draft.title,
            objective=draft.objective,
            recommendation=draft.recommendation,
            rationale=draft.rationale,
            relevant_alternatives=draft.relevant_alternatives,
            resources=draft.resources,
            tradeoffs=draft.tradeoffs,
            risks=draft.risks,
            dependencies=draft.dependencies,
            assumptions=draft.assumptions,
            success_criteria=draft.success_criteria,
            dynamic_sections=[
                PlanSection(key=item.key, title=item.title, content=item.content)
                for item in draft.dynamic_sections
            ],
            milestones=milestones,
            tasks=tasks,
            conversation_version=detail.conversation.version,
            provider=str(metadata.get("provider")) if metadata.get("provider") is not None else provider.name,
            provider_model=str(metadata.get("model")) if isinstance(metadata.get("model"), str) else None,
            provider_request_id=str(metadata.get("request_id")) if isinstance(metadata.get("request_id"), str) else None,
            provider_metadata=metadata,
            created_at=datetime.now(timezone.utc),
        )
        return await repository.create_plan_revision(
            user.access_token, project_id, payload, plan
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc
    except PlanNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PlanConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise _analysis_http_error(exc) from exc


@app.get("/api/projects/{project_id}/plans", response_model=list[PlanRecord])
async def list_plans(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> list[PlanRecord]:
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return await repository.list_plans(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.get("/api/projects/{project_id}/plans/{plan_id}", response_model=PlanRecord)
async def get_plan(
    project_id: UUID,
    plan_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> PlanRecord:
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        plan = await repository.get_plan(user.access_token, project_id, plan_id)
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found.")
        return plan
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        raise _supabase_http_error(exc) from exc


@app.post("/api/feedback", response_model=FeedbackRecord, status_code=201)
async def submit_feedback(payload: FeedbackCreate) -> FeedbackRecord:
    """Accept feedback and persist it using configured storage."""
    try:
        return feedback_repository.create(payload)
    except StorageUnavailable as exc:
        logger.error("Feedback submission could not be stored.")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def require_admin(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    app_settings: Settings = Depends(get_settings),
) -> None:
    """Authorize admin endpoints using a constant-time header comparison."""
    import hmac

    expected = app_settings.admin_api_key
    if not x_admin_key or not hmac.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="A valid X-Admin-Key is required.")


@app.get(
    "/api/admin/feedback",
    response_model=list[FeedbackRecord],
    dependencies=[Depends(require_admin)],
)
async def list_feedback() -> list[FeedbackRecord]:
    """Return all feedback records for the admin panel."""
    try:
        return feedback_repository.list()
    except StorageUnavailable as exc:
        logger.error("Feedback listing failed because storage is unavailable.")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.patch(
    "/api/admin/feedback/{feedback_id}",
    response_model=FeedbackRecord,
    dependencies=[Depends(require_admin)],
)
async def update_feedback(
    feedback_id: UUID,
    payload: FeedbackStatusUpdate,
) -> FeedbackRecord:
    """Update an existing feedback item's workflow status."""
    try:
        record = feedback_repository.update_status(feedback_id, payload.status)
    except StorageUnavailable as exc:
        logger.error("Feedback update failed because storage is unavailable.")
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Feedback item not found.")
    return record


def _e2_error_response(exc: Exception) -> JSONResponse:
    """Map known E2 failures to stable, non-sensitive HTTP error envelopes."""
    if isinstance(exc, E2RateLimited):
        return JSONResponse(
            status_code=429,
            content=E2ErrorResponse(
                error="rate_limited",
                detail="The E2 request rate limit was reached.",
            ).model_dump(exclude_none=True),
            headers={"Retry-After": str(exc.retry_after)},
        )
    if isinstance(exc, E2PaidExecutionDisabled):
        return JSONResponse(
            status_code=503,
            content=E2ErrorResponse(
                error="paid_execution_disabled",
                detail="Paid provider execution is disabled by the approved zero budgets.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2TaskConflict):
        return JSONResponse(
            status_code=409,
            content=E2ErrorResponse(
                error="task_conflict",
                detail="The task cannot transition from its current state.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2InteractionInvalidRequest):
        return JSONResponse(
            status_code=422,
            content=E2ErrorResponse(
                error="invalid_request",
                detail="The E2 interaction request failed validation.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2ResourceNotFound):
        return JSONResponse(
            status_code=404,
            content=E2ErrorResponse(
                error="not_found",
                detail="The requested E2 resource was not found.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2StateVersionConflict):
        return JSONResponse(
            status_code=409,
            content=E2ErrorResponse(
                error="state_version_conflict",
                detail="Project state changed; reload before applying.",
                current_state_version=exc.current_version,
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2IdempotencyConflict):
        return JSONResponse(
            status_code=409,
            content=E2ErrorResponse(
                error="idempotency_conflict",
                detail="The idempotency key was already used for different content.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, E2ProposalConflict):
        return JSONResponse(
            status_code=409,
            content=E2ErrorResponse(
                error="proposal_conflict",
                detail="The proposal changed or has already been decided.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, StateOperationConflict):
        return JSONResponse(
            status_code=422,
            content=E2ErrorResponse(
                error="invalid_state_operation",
                detail=str(exc),
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, (SupabaseInvalidRequest, ValidationError)):
        return JSONResponse(
            status_code=422,
            content=E2ErrorResponse(
                error="invalid_state_request",
                detail="The E2 state request failed database validation.",
            ).model_dump(exclude_none=True),
        )
    if isinstance(exc, SupabaseTokenRejected):
        return JSONResponse(
            status_code=401,
            content=E2ErrorResponse(
                error="unauthorized",
                detail="The authenticated database request was rejected.",
            ).model_dump(exclude_none=True),
            headers={"WWW-Authenticate": "Bearer"},
        )
    return JSONResponse(
        status_code=503,
        content=E2ErrorResponse(
            error="storage_unavailable",
            detail="E2 project storage is unavailable.",
        ).model_dump(exclude_none=True),
    )


def _e2_rate_identity(
    request: Request,
    app_settings: Settings,
    user_id: UUID,
) -> tuple[str, str]:
    """Derive a peer fingerprint and backend-only proof for the SQL rate limiter."""
    if app_settings.e2_ip_hash_secret is None or request.client is None:
        raise SupabaseUnavailable("E2 rate-limit identity is not configured.")
    secret = app_settings.e2_ip_hash_secret.get_secret_value().encode("utf-8")
    peer_ip = request.client.host
    fingerprint = hmac.new(
        secret,
        peer_ip.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    signature = hmac.new(
        secret,
        f"{user_id}:{fingerprint}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return fingerprint, signature


@app.get(
    "/api/v2/projects",
    response_model=ProjectPage,
    responses={401: {"model": E2ErrorResponse}},
)
async def list_e2_projects(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectPage | JSONResponse:
    """List projects visible to the caller through Supabase RLS."""
    try:
        items, has_more = await repository.list_e2_projects_page(
            user.access_token,
            limit=limit,
            offset=offset,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)
    return ProjectPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.post(
    "/api/v2/projects",
    response_model=ProjectRecord,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
    },
)
async def create_e2_project(
    payload: E2ProjectCreateRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectRecord | JSONResponse:
    """Create a project; ownership is derived from the verified caller JWT."""
    try:
        return await repository.create_e2_project(user.access_token, payload)
    except (E2IdempotencyConflict, SupabaseInvalidRequest) as exc:
        return _e2_error_response(exc)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}",
    response_model=ProjectRecord,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def get_e2_project(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectRecord | JSONResponse:
    """Return an owned project or the same not-found result used for hidden IDs."""
    try:
        project = await repository.get_project(user.access_token, project_id)
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)
    if project is None:
        return _e2_error_response(E2ResourceNotFound())
    return project


@app.get(
    "/api/v2/projects/{project_id}/state",
    response_model=ProjectStateView,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def get_e2_project_state(
    project_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectStateView | JSONResponse:
    """Read the single RLS-protected canonical state for a project."""
    try:
        state = await repository.get_e2_project_state(
            user.access_token,
            project_id,
        )
    except (E2ResourceNotFound, SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)
    if state is None:
        return _e2_error_response(E2ResourceNotFound())
    return state


@app.get(
    "/api/v2/projects/{project_id}/state/changes",
    response_model=StateChangePage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_state_changes(
    project_id: UUID,
    after_version: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> StateChangePage | JSONResponse:
    """Page persisted state changes using an exclusive version cursor."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_state_changes(
            user.access_token,
            project_id,
            after_version=after_version,
            limit=limit,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)
    return StateChangePage(
        items=tuple(items),
        next_after_version=items[-1].to_version if has_more and items else None,
        limit=limit,
    )


@app.post(
    "/api/v2/projects/{project_id}/state/patches",
    response_model=ProjectStateView,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
    },
)
async def apply_e2_project_state_patch(
    project_id: UUID,
    payload: StatePatchRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProjectStateView | JSONResponse:
    """Validate a user-authored state change, then commit it with database CAS."""
    try:
        current = await repository.get_e2_project_state(
            user.access_token,
            project_id,
        )
        if current is None:
            return _e2_error_response(E2ResourceNotFound())
        patch = StatePatch(
            project_id=project_id,
            base_state_version=payload.base_state_version,
            task_id=payload.task_id,
            idempotency_key=payload.idempotency_key,
            operations=payload.operations,
            evidence=payload.evidence,
        )
        try:
            apply_state_patch(current, patch)
        except StateVersionConflict:
            return await repository.apply_e2_state_patch(
                user.access_token,
                patch,
            )
        return await repository.apply_e2_state_patch(user.access_token, patch)
    except (
        E2IdempotencyConflict,
        E2ResourceNotFound,
        E2StateVersionConflict,
        StateOperationConflict,
        ValidationError,
        SupabaseInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/proposals",
    response_model=ProposalPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_project_proposals(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProposalPage | JSONResponse:
    """List proposals visible under the authenticated project-owner policy."""
    try:
        project = await repository.get_project(user.access_token, project_id)
        if project is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_project_proposals(
            user.access_token,
            project_id,
            limit=limit,
            offset=offset,
        )
    except (SupabaseUnavailable, SupabaseTokenRejected) as exc:
        return _e2_error_response(exc)
    return ProposalPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.post(
    "/api/v2/projects/{project_id}/proposals",
    response_model=ProposalResource,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
    },
)
async def create_e2_project_proposal(
    project_id: UUID,
    payload: ProposalCreateRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProposalResource | JSONResponse:
    """Store an immutable user-authored proposal; it remains pending for review."""
    try:
        current = await repository.get_e2_project_state(
            user.access_token,
            project_id,
        )
        if current is None:
            return _e2_error_response(E2ResourceNotFound())
        proposal = StatePatchProposal(
            proposal_id=payload.proposal_id,
            project_id=project_id,
            base_state_version=payload.base_state_version,
            task_id=payload.task_id,
            initiated_by=user.user_id,
            author_type="user",
            created_at=datetime.now(timezone.utc),
            operations=payload.operations,
            evidence=payload.evidence,
        )
        validation_patch = StatePatch(
            project_id=project_id,
            base_state_version=payload.base_state_version,
            task_id=payload.task_id,
            idempotency_key=payload.proposal_id,
            operations=payload.operations,
            evidence=payload.evidence,
        )
        try:
            apply_state_patch(current, validation_patch)
        except StateVersionConflict:
            return await repository.create_e2_project_proposal(
                user.access_token,
                proposal,
            )
        return await repository.create_e2_project_proposal(
            user.access_token,
            proposal,
        )
    except (
        E2ResourceNotFound,
        E2StateVersionConflict,
        StateOperationConflict,
        ValidationError,
        SupabaseInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.post(
    "/api/v2/projects/{project_id}/proposals/{proposal_id}/decision",
    response_model=ProposalDecisionResponse,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
    },
)
async def decide_e2_project_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: ProposalDecisionRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> ProposalDecisionResponse | JSONResponse:
    """Approve or reject the exact proposal digest at its expected state version."""
    try:
        return await repository.decide_e2_project_proposal(
            user.access_token,
            project_id,
            proposal_id,
            payload,
        )
    except (
        E2ProposalConflict,
        E2ResourceNotFound,
        E2StateVersionConflict,
        SupabaseInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.post(
    "/api/v2/projects/{project_id}/conversations",
    response_model=E2ConversationRecord,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def create_e2_conversation(
    project_id: UUID,
    payload: E2ConversationCreateRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2ConversationRecord | JSONResponse:
    """Create an owner-scoped E2 conversation with retry-safe request identity."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        record, _ = await repository.create_e2_conversation(
            user.access_token,
            project_id,
            payload.client_request_id,
            payload.title,
        )
        return record
    except (
        E2IdempotencyConflict,
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/conversations",
    response_model=E2ConversationPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_conversations(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2ConversationPage | JSONResponse:
    """List persistent conversations for an owned project."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_conversations(
            user.access_token,
            project_id,
            limit=limit,
            offset=offset,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2ConversationPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.get(
    "/api/v2/projects/{project_id}/conversations/{conversation_id}/messages",
    response_model=E2MessagePage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_messages(
    project_id: UUID,
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    before_position: int | None = Query(default=None, ge=1),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2MessagePage | JSONResponse:
    """Page persistent conversation history from newest to oldest cursor."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        conversation = await repository.get_e2_conversation(
            user.access_token,
            project_id,
            conversation_id,
        )
        if conversation is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_messages(
            user.access_token,
            project_id,
            conversation_id,
            limit=limit,
            before_position=before_position,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2MessagePage(
        items=tuple(items),
        next_before_position=items[0].position if has_more and items else None,
        limit=limit,
    )


@app.post(
    "/api/v2/projects/{project_id}/conversations/{conversation_id}/messages",
    response_model=E2MessageSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        429: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def submit_e2_message(
    project_id: UUID,
    conversation_id: UUID,
    payload: E2MessageSubmitRequest,
    request: Request,
    user: VerifiedUser = Depends(get_verified_user),
    app_settings: Settings = Depends(get_settings),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2MessageSubmissionResponse | JSONResponse:
    """Persist a user message and queued AI task atomically; no provider call occurs here."""
    try:
        fingerprint, signature = _e2_rate_identity(
            request, app_settings, user.user_id
        )
        message, task, duplicate = await repository.submit_e2_message(
            user.access_token,
            project_id,
            conversation_id,
            payload.client_request_id,
            payload.content,
            payload.expected_state_version,
            payload.action,
            fingerprint,
            signature,
        )
        return E2MessageSubmissionResponse(
            user_message=message,
            task=task,
            duplicate=duplicate,
        )
    except (
        E2IdempotencyConflict,
        E2RateLimited,
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.post(
    "/api/v2/projects/{project_id}/tasks",
    response_model=E2TaskSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        409: {"model": E2ErrorResponse},
        429: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def submit_e2_task(
    project_id: UUID,
    payload: E2TaskSubmitRequest,
    request: Request,
    user: VerifiedUser = Depends(get_verified_user),
    app_settings: Settings = Depends(get_settings),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2TaskSubmissionResponse | JSONResponse:
    """Persist an idempotent task and its first event without running a provider."""
    try:
        fingerprint, signature = _e2_rate_identity(
            request, app_settings, user.user_id
        )
        task, duplicate = await repository.submit_e2_task(
            user.access_token,
            project_id,
            conversation_id=payload.conversation_id,
            task_type=payload.task_type,
            idempotency_key=payload.idempotency_key,
            expected_state_version=payload.expected_state_version,
            input_payload=payload.input_payload,
            ip_fingerprint=fingerprint,
            request_signature=signature,
        )
        return E2TaskSubmissionResponse(task=task, duplicate=duplicate)
    except (
        E2IdempotencyConflict,
        E2RateLimited,
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/tasks",
    response_model=E2TaskPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_tasks(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2TaskPage | JSONResponse:
    """Page durable tasks for an owned project."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_tasks(
            user.access_token,
            project_id,
            limit=limit,
            offset=offset,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2TaskPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.get(
    "/api/v2/tasks/{task_id}",
    response_model=E2TaskRecord,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def get_e2_task(
    task_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2TaskRecord | JSONResponse:
    """Read task status through caller-JWT RLS."""
    try:
        task = await repository.get_e2_task(user.access_token, task_id)
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    if task is None:
        return _e2_error_response(E2ResourceNotFound())
    return task


@app.post(
    "/api/v2/tasks/{task_id}/cancel",
    response_model=E2TaskRecord,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}, 409: {"model": E2ErrorResponse}},
)
async def cancel_e2_task(
    task_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2TaskRecord | JSONResponse:
    """Cancel a queued task or request cancellation of a leased task."""
    try:
        return await repository.cancel_e2_task(user.access_token, task_id)
    except (
        E2ResourceNotFound,
        E2TaskConflict,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/tasks/{task_id}/events",
    response_model=E2TaskEventPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_task_events(
    task_id: UUID,
    after_event_id: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2TaskEventPage | JSONResponse:
    """Replay task events after an exclusive task-local event cursor."""
    try:
        if await repository.get_e2_task(user.access_token, task_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_task_events(
            user.access_token,
            task_id,
            after_event_id=after_event_id,
            limit=limit,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2TaskEventPage(
        items=tuple(items),
        next_after_event_id=items[-1].event_id if has_more and items else None,
        limit=limit,
    )


@app.get(
    "/api/v2/tasks/{task_id}/events/stream",
    response_model=None,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def stream_e2_task_events(
    task_id: UUID,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> StreamingResponse | JSONResponse:
    """Stream durable task events; reconnect with Last-Event-ID for replay."""
    try:
        if await repository.get_e2_task(user.access_token, task_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        cursor = int(last_event_id) if last_event_id else 0
        if cursor < 0:
            raise ValueError
    except ValueError:
        return JSONResponse(
            status_code=400,
            content=E2ErrorResponse(
                error="invalid_event_cursor",
                detail="Last-Event-ID must be a non-negative integer.",
            ).model_dump(exclude_none=True),
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)

    async def event_stream() -> AsyncIterator[str]:
        nonlocal cursor
        while not await request.is_disconnected():
            try:
                events, _ = await repository.list_e2_task_events(
                    user.access_token,
                    task_id,
                    after_event_id=cursor,
                    limit=100,
                )
            except (SupabaseTokenRejected, SupabaseUnavailable):
                yield 'event: error\ndata: {"error":"storage_unavailable"}\n\n'
                return
            if not events:
                yield ": keep-alive\n\n"
                await asyncio.sleep(1)
                continue
            for event in events:
                cursor = event.event_id
                yield (
                    f"id: {event.event_id}\n"
                    f"event: {event.event_type}\n"
                    f"data: {json.dumps(event.model_dump(mode='json'), separators=(',', ':'))}\n\n"
                )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get(
    "/api/v2/usage",
    response_model=E2UsageStatus,
    responses={401: {"model": E2ErrorResponse}},
)
async def get_e2_usage(
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2UsageStatus | JSONResponse:
    """Expose the locked zero budgets and paid-provider block explicitly."""
    try:
        return await repository.get_e2_usage_status(user.access_token)
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)


@app.post(
    "/api/v2/memory",
    response_model=E2MemoryRecord,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def create_e2_memory(
    payload: E2MemoryCreateRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2MemoryRecord | JSONResponse:
    """Persist explicit user assertions as memory; no AI inference is accepted."""
    try:
        return await repository.create_e2_memory(
            user.access_token,
            client_request_id=payload.client_request_id,
            scope=payload.scope,
            project_id=payload.project_id,
            conversation_id=payload.conversation_id,
            memory_type=payload.memory_type,
            content=payload.content,
            source_id=payload.source_id,
        )
    except (
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/memory",
    response_model=E2MemoryPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_memory(
    scope: str = Query(pattern="^(user|project|conversation)$"),
    query: str = Query(min_length=1, max_length=2000),
    project_id: UUID | None = None,
    conversation_id: UUID | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2MemoryPage | JSONResponse:
    """Select active memory by explicit scope and owned resource identifiers."""
    if (scope == "user" and (project_id is not None or conversation_id is not None)) or (
        scope == "project" and (project_id is None or conversation_id is not None)
    ) or (scope == "conversation" and (project_id is None or conversation_id is None)):
        return _e2_error_response(E2InteractionInvalidRequest("Invalid memory scope."))
    try:
        items = await repository.retrieve_e2_memory(
            user.access_token,
            scope=scope,
            project_id=project_id,
            conversation_id=conversation_id,
            query=query,
            limit=limit,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2MemoryPage(items=tuple(items), limit=limit)


@app.post(
    "/api/v2/projects/{project_id}/research",
    response_model=E2ResearchRecord,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def create_e2_research_source(
    project_id: UUID,
    payload: E2ResearchCreateRequest,
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2ResearchRecord | JSONResponse:
    """Record a user-supplied source as unverified evidence, never verified research."""
    try:
        return await repository.create_e2_research_record(
            user.access_token,
            project_id,
            client_request_id=payload.client_request_id,
            source_url=payload.source_url,
            title=payload.title,
            excerpt=payload.excerpt,
            content_hash=payload.content_hash,
            evidence_locator=payload.evidence_locator,
        )
    except (
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/research",
    response_model=E2ResearchPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_research_sources(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2ResearchPage | JSONResponse:
    """Page user-supplied, explicitly unverified research source records."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_research_records(
            user.access_token,
            project_id,
            limit=limit,
            offset=offset,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2ResearchPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.post(
    "/api/v2/projects/{project_id}/documents",
    response_model=E2DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def create_e2_document_upload(
    project_id: UUID,
    payload: E2DocumentUploadRequest,
    user: VerifiedUser = Depends(get_verified_user),
    app_settings: Settings = Depends(get_settings),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2DocumentUploadResponse | JSONResponse:
    """Create private upload metadata and a short-lived signed upload capability."""
    extensions = {
        "pdf": ("pdf", {"application/pdf"}),
        "docx": (
            "docx",
            {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
        ),
        "txt": ("txt", {"text/plain"}),
        "md": ("markdown", {"text/markdown", "text/plain"}),
        "markdown": ("markdown", {"text/markdown", "text/plain"}),
        "csv": ("csv", {"text/csv", "application/csv"}),
        "xlsx": (
            "xlsx",
            {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
        ),
    }
    if (
        "/" in payload.filename
        or "\\" in payload.filename
        or any(ord(char) < 32 for char in payload.filename)
        or payload.byte_size > app_settings.e2_document_max_bytes
    ):
        return _e2_error_response(
            E2InteractionInvalidRequest("Invalid document name or size.")
        )
    extension = payload.filename.rsplit(".", 1)[-1].casefold()
    format_entry = extensions.get(extension)
    if format_entry is None or payload.media_type.casefold() not in format_entry[1]:
        return _e2_error_response(
            E2InteractionInvalidRequest("Document format and media type do not match.")
        )
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        document, upload_url, upload_token, duplicate = await repository.create_e2_document(
            user.access_token,
            project_id,
            client_request_id=payload.client_request_id,
            filename=payload.filename,
            media_type=payload.media_type.casefold(),
            document_format=format_entry[0],
            byte_size=payload.byte_size,
            content_hash=payload.content_hash.casefold(),
        )
        return E2DocumentUploadResponse(
            document=document,
            upload_url=upload_url,
            upload_token=upload_token,
            duplicate=duplicate,
        )
    except (
        E2IdempotencyConflict,
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/documents",
    response_model=E2DocumentPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def list_e2_documents(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2DocumentPage | JSONResponse:
    """List uploaded document metadata without exposing object contents."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        items, has_more = await repository.list_e2_documents(
            user.access_token,
            project_id,
            limit=limit,
            offset=offset,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2DocumentPage(
        items=tuple(items),
        next_offset=offset + limit if has_more else None,
        limit=limit,
    )


@app.post(
    "/api/v2/documents/{document_id}/complete",
    response_model=E2DocumentCompletionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"model": E2ErrorResponse},
        404: {"model": E2ErrorResponse},
        422: {"model": E2ErrorResponse},
        503: {"model": E2ErrorResponse},
    },
)
async def complete_e2_document_upload(
    document_id: UUID,
    user: VerifiedUser = Depends(get_verified_user),
    app_settings: Settings = Depends(get_settings),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2DocumentCompletionResponse | JSONResponse:
    """Verify uploaded bytes and enqueue durable document extraction."""
    try:
        document = await repository.get_e2_document(user.access_token, document_id)
        if document is None:
            return _e2_error_response(E2ResourceNotFound())
        result = await repository.complete_e2_document_upload(
            user.access_token,
            document,
            max_bytes=app_settings.e2_document_max_bytes,
        )
        return E2DocumentCompletionResponse.model_validate(result)
    except (
        E2ResourceNotFound,
        E2InteractionInvalidRequest,
        SupabaseTokenRejected,
        SupabaseUnavailable,
    ) as exc:
        return _e2_error_response(exc)


@app.get(
    "/api/v2/projects/{project_id}/documents/{document_id}/blocks",
    response_model=E2DocumentBlockPage,
    responses={401: {"model": E2ErrorResponse}, 404: {"model": E2ErrorResponse}},
)
async def retrieve_e2_document_blocks(
    project_id: UUID,
    document_id: UUID,
    query: str = Query(min_length=1, max_length=2000),
    after_order: int = Query(default=-1, ge=-1),
    limit: int = Query(default=50, ge=1, le=100),
    user: VerifiedUser = Depends(get_verified_user),
    repository: SupabaseRepository = Depends(get_supabase_repository),
) -> E2DocumentBlockPage | JSONResponse:
    """Search ready extracted blocks with persisted format-specific evidence locators."""
    try:
        if await repository.get_project(user.access_token, project_id) is None:
            return _e2_error_response(E2ResourceNotFound())
        document = await repository.get_e2_document(user.access_token, document_id)
        if document is None or document.project_id != project_id:
            return _e2_error_response(E2ResourceNotFound())
        if document.extraction_status != "ready":
            return JSONResponse(
                status_code=409,
                content=E2ErrorResponse(
                    error="document_not_ready",
                    detail="Document extraction is not complete.",
                ).model_dump(exclude_none=True),
            )
        items, has_more = await repository.retrieve_e2_document_blocks(
            user.access_token,
            project_id=project_id,
            document_id=document_id,
            query=query,
            after_order=after_order,
            limit=limit,
        )
    except (SupabaseTokenRejected, SupabaseUnavailable) as exc:
        return _e2_error_response(exc)
    return E2DocumentBlockPage(
        items=tuple(items),
        next_after_order=items[-1].block_order if has_more and items else None,
        limit=limit,
    )
