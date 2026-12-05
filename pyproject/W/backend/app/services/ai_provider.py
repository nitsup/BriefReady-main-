"""AI provider abstraction with an offline-safe default.

The public ``adaption`` SDK is installed as the primary integration dependency.
Its currently documented API is for dataset operations and does not provide
text-completion/inference endpoints, so this adapter refuses unsupported calls
instead of pretending a dataset operation is a brief-generation API.
"""

from abc import ABC, abstractmethod
from typing import Any

from app.config import Settings, get_settings


class AIProviderError(RuntimeError):
    """Raised when a configured provider cannot complete an AI request."""


class AIProviderUpstreamError(AIProviderError):
    """Raised when a live provider returns a malformed or failed response."""


class AIProvider(ABC):
    """Interface for providers that can produce structured analysis payloads."""

    name: str
    configured: bool

    @abstractmethod
    async def analyze(self, original_text: str, preset: str) -> dict[str, Any] | None:
        """Return an optional provider-produced analysis payload."""


class MockAIProvider(AIProvider):
    """Offline adapter; deterministic analysis is performed by the domain service."""

    name = "mock"
    configured = True

    async def analyze(self, original_text: str, preset: str) -> None:
        """Use the deterministic local analyzer instead of a network service."""
        return None


class AdaptionAIProvider(AIProvider):
    """Adaption SDK adapter with explicit capability checks."""

    name = "adaption"

    def __init__(self, api_key: str | None) -> None:
        self.configured = bool(api_key)
        self._client: Any | None = None
        if api_key:
            try:
                from adaption import Adaption
            except ImportError as exc:
                raise AIProviderError(
                    "The adaption package is required for the configured provider."
                ) from exc
            self._client = Adaption(api_key=api_key)

    async def analyze(self, original_text: str, preset: str) -> dict[str, Any] | None:
        """Call a supported generation capability, or fail explicitly if absent."""
        if self._client is None:
            raise AIProviderError("ADAPTION_API_KEY is required for the adaption provider.")

        # Accommodate inference-capable extensions without assuming undocumented
        # methods on the published SDK's dataset-focused client.
        generate = getattr(self._client, "generate", None)
        if generate is None:
            raise AIProviderError(
                "The installed adaption SDK has no documented text-generation "
                "endpoint. Select AI_PROVIDER=mock or provide a compatible adapter."
            )
        result = generate(original_text=original_text, preset=preset)
        if hasattr(result, "__await__"):
            result = await result
        if not isinstance(result, dict):
            raise AIProviderUpstreamError(
                "The adaption generation adapter returned an invalid payload."
            )
        return result


def get_ai_provider(settings: Settings | None = None) -> AIProvider:
    """Construct the configured provider without requiring credentials in mock mode."""
    settings = settings or get_settings()
    provider_name = settings.ai_provider.strip().lower()
    if provider_name in {"mock", "fallback", "deterministic"}:
        return MockAIProvider()
    if provider_name == "adaption":
        return AdaptionAIProvider(settings.adaption_api_key)
    raise AIProviderError(f"Unsupported AI_PROVIDER value: {settings.ai_provider!r}.")
