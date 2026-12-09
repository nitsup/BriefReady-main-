"""AI provider abstraction with an explicitly selected deterministic fallback."""

from abc import ABC, abstractmethod
import json
from uuid import UUID

from app.config import Settings, get_settings
from app.schemas import ConversationDetail, ProjectRecord
from app.services.ai_analysis import AIAnalysisDraft, ANALYSIS_INSTRUCTIONS
from app.services.ai_discovery import AIDiscoveryTurn, DISCOVERY_INSTRUCTIONS
from app.services.ai_plan import AIPlanDraft, PLAN_INSTRUCTIONS


class AIProviderError(RuntimeError):
    """Raised when a configured provider cannot complete an AI request."""


class AIProviderUpstreamError(AIProviderError):
    """Raised when a live provider returns a malformed or failed response."""


class AIProviderRateLimitError(AIProviderError):
    """Raised when the provider rejects a request due to rate limiting."""

    def __init__(self, message: str, retry_after: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AIProviderTimeoutError(AIProviderError):
    """Raised when the provider does not complete within its request timeout."""


class AIProvider(ABC):
    """Interface for structured analysis and real conversational inference."""

    name: str
    configured: bool

    @abstractmethod
    async def analyze(self, original_text: str, preset: str) -> AIAnalysisDraft | None:
        """Return a validated provider draft, or None for deterministic analysis."""

    @abstractmethod
    async def continue_discovery(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        user_message_id: UUID,
        user_content: str,
        action: str = "respond",
    ) -> AIDiscoveryTurn:
        """Generate one response using the project and persisted conversation context."""

    @abstractmethod
    async def generate_plan(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        requested_format: str | None = None,
    ) -> tuple[AIPlanDraft, dict[str, object]]:
        """Generate a validated plan and provider metadata."""


class MockAIProvider(AIProvider):
    """Offline adapter for deterministic analysis, never a fake conversation."""

    name = "mock"
    configured = True

    async def analyze(self, original_text: str, preset: str) -> None:
        """Use the deterministic local analyzer instead of a network service."""
        return None

    async def continue_discovery(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        user_message_id: UUID,
        user_content: str,
        action: str = "respond",
    ) -> AIDiscoveryTurn:
        """Reject conversational requests rather than fabricate an AI response."""
        raise AIProviderError(
            "Project conversations require a configured live AI provider."
        )

    async def generate_plan(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        requested_format: str | None = None,
    ) -> tuple[AIPlanDraft, dict[str, object]]:
        raise AIProviderError(
            "Project plans require a configured live AI provider."
        )


class AdaptionAIProvider(AIProvider):
    """Generate validated project analyses and discovery turns with Adaption."""

    name = "adaption"

    def __init__(
        self,
        api_key: str | None,
        model: str | None,
        timeout_seconds: float,
    ) -> None:
        self._api_key = api_key
        self._model = model.strip() if model else None
        self._timeout_seconds = timeout_seconds
        self.configured = bool(self._api_key and self._model)

    async def analyze(self, original_text: str, preset: str) -> AIAnalysisDraft:
        """Generate one structured analysis and reject invalid provider output."""
        output, _metadata = await self._generate_json(
            instructions=ANALYSIS_INSTRUCTIONS,
            input_payload={"original_text": original_text, "preset": preset},
            max_output_tokens=4_000,
        )
        try:
            return AIAnalysisDraft.model_validate_json(output)
        except (ValueError, TypeError) as exc:
            raise AIProviderUpstreamError(
                "The Adaption provider returned invalid structured analysis."
            ) from exc

    async def continue_discovery(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        user_message_id: UUID,
        user_content: str,
        action: str = "respond",
    ) -> AIDiscoveryTurn:
        """Generate an adaptive reply and structured project-state update."""
        messages = [
            {
                "id": str(message.id),
                "role": message.role,
                "content": message.content,
            }
            for message in conversation.messages[-40:]
        ]
        messages.append(
            {
                "id": str(user_message_id),
                "role": "user",
                "content": user_content,
            }
        )
        output, metadata = await self._generate_json(
            instructions=DISCOVERY_INSTRUCTIONS,
            input_payload={
                "project": {
                    "title": project.title,
                    "description": project.description,
                    "project_type": project.project_type,
                    "custom_project_type": project.custom_project_type,
                },
                "action": action,
                "current_discovery_state": conversation.conversation.state.model_dump(
                    mode="json"
                ),
                "conversation": messages,
            },
            max_output_tokens=5_000,
        )
        try:
            draft = AIDiscoveryTurn.model_validate_json(output)
            draft.provider_metadata = metadata  # type: ignore[attr-defined]
            return draft
        except (ValueError, TypeError) as exc:
            raise AIProviderUpstreamError(
                "The Adaption provider returned invalid discovery output."
            ) from exc

    async def generate_plan(
        self,
        project: ProjectRecord,
        conversation: ConversationDetail,
        requested_format: str | None = None,
    ) -> tuple[AIPlanDraft, dict[str, object]]:
        messages = [
            {"id": str(message.id), "role": message.role, "content": message.content}
            for message in conversation.messages[-60:]
        ]
        output, metadata = await self._generate_json(
            instructions=PLAN_INSTRUCTIONS,
            input_payload={
                "project": {
                    "title": project.title,
                    "description": project.description,
                    "project_type": project.project_type,
                    "custom_project_type": project.custom_project_type,
                },
                "conversation": messages,
                "discovery_state": conversation.conversation.state.model_dump(mode="json"),
                "conversation_version": conversation.conversation.version,
                "requested_format": requested_format,
            },
            max_output_tokens=8_000,
        )
        try:
            return AIPlanDraft.model_validate_json(output), metadata
        except (ValueError, TypeError) as exc:
            raise AIProviderUpstreamError(
                "The Adaption provider returned invalid plan output."
            ) from exc

    async def _generate_json(
        self,
        *,
        instructions: str,
        input_payload: dict[str, object],
        max_output_tokens: int,
    ) -> tuple[str, dict[str, object]]:
        """Call the configured Responses API and return completed JSON text."""
        if not self._api_key:
            raise AIProviderError("ADAPTION_API_KEY is required for the adaption provider.")
        if not self._model:
            raise AIProviderError(
                "ADAPTION_MODEL must be set to a model available to this Adaption account."
            )

        try:
            import adaption
            from adaption import AsyncAdaption
        except ImportError as exc:
            raise AIProviderError(
                "The adaption package is required for the configured provider."
            ) from exc

        try:
            async with AsyncAdaption(
                api_key=self._api_key,
                timeout=self._timeout_seconds,
            ) as client:
                response = await client.responses.create(
                    model=self._model,
                    instructions=instructions,
                    input=json.dumps(input_payload, ensure_ascii=False),
                    max_output_tokens=max_output_tokens,
                    temperature=0,
                    store=False,
                )
        except adaption.RateLimitError as exc:
            response = getattr(exc, "response", None)
            headers = getattr(response, "headers", {})
            retry_after = headers.get("retry-after") if headers else None
            raise AIProviderRateLimitError(
                "The Adaption provider rate limit was reached.",
                retry_after=retry_after,
            ) from exc
        except adaption.APITimeoutError as exc:
            raise AIProviderTimeoutError(
                "The Adaption provider request timed out."
            ) from exc
        except adaption.APIConnectionError as exc:
            raise AIProviderError(
                "The Adaption provider could not be reached."
            ) from exc
        except adaption.APIStatusError as exc:
            raise AIProviderError(
                f"The Adaption provider returned HTTP {exc.status_code}."
            ) from exc

        if response.status != "completed" or not response.output_text:
            raise AIProviderUpstreamError(
                "The Adaption provider returned an incomplete or empty response."
            )
        def _get(obj: object, name: str, default: object = None) -> object:
            if isinstance(obj, dict):
                return obj.get(name, default)
            return getattr(obj, name, default)

        usage = _get(response, "usage")
        usage_data: dict[str, object] = {}
        if usage is not None:
            for source_name, key in (
                ("input_tokens", "input_tokens"),
                ("output_tokens", "output_tokens"),
                ("total_tokens", "total_tokens"),
            ):
                value = _get(usage, source_name)
                if isinstance(value, int):
                    usage_data[key] = value

        metadata: dict[str, object] = {
            "provider": "adaption",
            "model": _get(response, "model", self._model),
            "request_id": _get(response, "id"),
        }
        if usage_data:
            metadata["usage"] = usage_data
        return response.output_text, metadata


def get_ai_provider(settings: Settings | None = None) -> AIProvider:
    """Construct the configured provider without requiring credentials in mock mode."""
    settings = settings or get_settings()
    provider_name = settings.ai_provider.strip().lower()
    if provider_name in {"mock", "fallback", "deterministic"}:
        return MockAIProvider()
    if provider_name == "adaption":
        return AdaptionAIProvider(
            settings.adaption_api_key,
            settings.adaption_model,
            settings.adaption_timeout_seconds,
        )
    raise AIProviderError(f"Unsupported AI_PROVIDER value: {settings.ai_provider!r}.")
