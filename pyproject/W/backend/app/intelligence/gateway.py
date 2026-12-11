"""Minimal provider injection and error normalization for E2."""

from enum import Enum
from typing import Protocol

from app.intelligence.contracts import (
    GenerationRequest,
    GenerationResponse,
    ProviderCapabilities,
)


class ProviderErrorCategory(str, Enum):
    """Provider-neutral categories used to classify failed requests."""

    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    UNAVAILABLE = "unavailable"
    INVALID_REQUEST = "invalid_request"
    INVALID_RESPONSE = "invalid_response"
    AUTHENTICATION = "authentication"
    UNKNOWN = "unknown"


_SAFE_ERROR_MESSAGES = {
    ProviderErrorCategory.TIMEOUT: "The provider request timed out.",
    ProviderErrorCategory.RATE_LIMIT: "The provider rate limit was reached.",
    ProviderErrorCategory.UNAVAILABLE: "The provider could not be reached.",
    ProviderErrorCategory.INVALID_REQUEST: "The provider rejected the request.",
    ProviderErrorCategory.INVALID_RESPONSE: "The provider returned an invalid response.",
    ProviderErrorCategory.AUTHENTICATION: "The provider could not authenticate the request.",
    ProviderErrorCategory.UNKNOWN: "The provider request failed.",
}


class ProviderError(RuntimeError):
    """A normalized provider failure with a safe message and diagnostic type."""

    def __init__(
        self,
        category: ProviderErrorCategory,
        *,
        retryable: bool,
    ) -> None:
        super().__init__(_SAFE_ERROR_MESSAGES[category])
        self.category = category
        self.retryable = retryable
        self.source_type: str | None = None


class IntelligenceProvider(Protocol):
    """The small interface implemented by an injected provider."""

    name: str
    capabilities: ProviderCapabilities

    async def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Generate one response for a validated request."""


def normalize_provider_error(error: Exception) -> ProviderError:
    """Convert common transport failures to safe, provider-neutral errors."""
    if isinstance(error, ProviderError):
        normalized = ProviderError(error.category, retryable=error.retryable)
        normalized.source_type = error.source_type
        return normalized
    if isinstance(error, TimeoutError):
        normalized = ProviderError(ProviderErrorCategory.TIMEOUT, retryable=True)
        normalized.source_type = type(error).__name__
        return normalized
    if isinstance(error, ConnectionError):
        normalized = ProviderError(ProviderErrorCategory.UNAVAILABLE, retryable=True)
        normalized.source_type = type(error).__name__
        return normalized
    raise error


class IntelligenceGateway:
    """Dispatch requests to an explicitly injected provider."""

    def __init__(self, provider: IntelligenceProvider) -> None:
        self._provider = provider

    @property
    def provider_name(self) -> str:
        return self._provider.name

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._provider.capabilities

    async def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Return provider output or raise a normalized provider error."""
        try:
            response = await self._provider.generate(request)
        except (ProviderError, TimeoutError, ConnectionError) as exc:
            raise normalize_provider_error(exc) from None

        if not isinstance(response, GenerationResponse):
            raise ProviderError(
                ProviderErrorCategory.INVALID_RESPONSE,
                retryable=False,
            )
        if (
            response.provider != self._provider.name
            or response.is_mock != self._provider.capabilities.is_mock
        ):
            raise ProviderError(
                ProviderErrorCategory.INVALID_RESPONSE,
                retryable=False,
            )
        return response
