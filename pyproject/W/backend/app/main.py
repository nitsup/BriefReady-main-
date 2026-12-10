"""FastAPI application entry point for BriefReady."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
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
    SupabaseRepository,
    SupabaseTokenRejected,
    SupabaseUnavailable,
    PlanConflict,
    PlanNotFound,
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
        content={"error": "validation_error", "detail": exc.errors(include_url=False)},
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
