"""Deterministic, explicitly marked mock provider for local tests."""

from app.intelligence.contracts import (
    GenerationRequest,
    GenerationResponse,
    ProviderCapabilities,
)


class MockIntelligenceProvider:
    """Return a deterministic marker, never a simulated AI answer."""

    name = "mock"
    capabilities = ProviderCapabilities(is_mock=True)

    async def generate(self, request: GenerationRequest) -> GenerationResponse:
        return GenerationResponse(
            output=f"[MOCK] Received task '{request.task}' with {len(request.input)} input characters.",
            provider=self.name,
            is_mock=True,
        )
