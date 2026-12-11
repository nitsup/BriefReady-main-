"""Provider-neutral intelligence primitives for the E2 implementation."""

from app.intelligence.contracts import (
    GenerationRequest,
    GenerationResponse,
    ProviderCapabilities,
    ProviderUsage,
)
from app.intelligence.gateway import (
    IntelligenceGateway,
    IntelligenceProvider,
    ProviderError,
    ProviderErrorCategory,
    normalize_provider_error,
)

__all__ = [
    "GenerationRequest",
    "GenerationResponse",
    "IntelligenceGateway",
    "IntelligenceProvider",
    "ProviderCapabilities",
    "ProviderError",
    "ProviderErrorCategory",
    "ProviderUsage",
    "normalize_provider_error",
]
