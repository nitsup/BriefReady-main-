"""AI provider abstraction with an explicitly selected deterministic fallback."""

from abc import ABC, abstractmethod
import json

from app.config import Settings, get_settings
from app.services.ai_analysis import AIAnalysisDraft, ANALYSIS_INSTRUCTIONS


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
    """Interface for providers that can produce structured analysis payloads."""

    name: str
    configured: bool

    @abstractmethod
    async def analyze(self, original_text: str, preset: str) -> AIAnalysisDraft | None:
        """Return a validated provider draft, or None for deterministic mode."""


class MockAIProvider(AIProvider):
    """Offline adapter; deterministic analysis is performed by the domain service."""

    name = "mock"
    configured = True

    async def analyze(self, original_text: str, preset: str) -> None:
        """Use the deterministic local analyzer instead of a network service."""
        return None


class AdaptionAIProvider(AIProvider):
    """Generate and validate structured analysis using Adaption's Responses API."""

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
                    instructions=ANALYSIS_INSTRUCTIONS,
                    input=json.dumps(
                        {"original_text": original_text, "preset": preset},
                        ensure_ascii=False,
                    ),
                    max_output_tokens=4_000,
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
        try:
            return AIAnalysisDraft.model_validate_json(response.output_text)
        except (ValueError, TypeError) as exc:
            raise AIProviderUpstreamError(
                "The Adaption provider returned invalid structured analysis."
            ) from exc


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
