"""FastAPI application entry point for BriefReady."""

import json
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from fastapi.exceptions import RequestValidationError

from app.config import Settings, get_settings
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ErrorResponse,
    FeedbackCreate,
    FeedbackRecord,
    FeedbackStatusUpdate,
    HealthResponse,
)
from app.services.ai_provider import (
    AIProviderError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
    get_ai_provider,
)
from app.services.brief_builder import build_analysis, build_analysis_from_ai
from app.storage import (
    MemoryFeedbackRepository,
    StorageUnavailable,
    create_feedback_repository,
)

logger = logging.getLogger("briefready")

app = FastAPI(title="BriefReady API", version="1.0.0")
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=r"https://[a-zA-Z0-9-]+\.pages\.dev",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key"],
    expose_headers=["X-Analysis-Source"],
)

feedback_repository = create_feedback_repository(settings)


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
    """Report service, storage, and provider configuration status."""
    try:
        provider = get_ai_provider(settings)
        provider_name = provider.name
        provider_configured = provider.configured
    except AIProviderError:
        provider_name = settings.ai_provider
        provider_configured = bool(settings.adaption_api_key)

    database_status = feedback_repository.backend
    if database_status == "postgresql" and not feedback_repository.check():
        database_status = "unavailable"
    degraded = database_status == "unavailable"
    return HealthResponse(
        status="degraded" if degraded else "ok",
        version=settings.app_version,
        database=database_status,
        provider=provider_name,
        provider_configured=provider_configured,
    )


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(payload: AnalyzeRequest, response: Response) -> AnalyzeResponse:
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
    except AIProviderRateLimitError as exc:
        logger.warning("AI provider rate limit reached.")
        headers = (
            {"Retry-After": exc.retry_after}
            if exc.retry_after and exc.retry_after.isdigit()
            else None
        )
        raise HTTPException(
            status_code=429,
            detail="The AI provider rate limit was reached.",
            headers=headers,
        ) from exc
    except AIProviderTimeoutError as exc:
        logger.warning("AI provider request timed out.")
        raise HTTPException(
            status_code=504,
            detail="The AI provider request timed out.",
        ) from exc
    except AIProviderUpstreamError as exc:
        logger.error("AI provider returned an invalid response: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except AIProviderError as exc:
        logger.warning("AI provider could not analyze request: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/analyze/stream")
async def analyze_stream(payload: AnalyzeRequest) -> StreamingResponse:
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
