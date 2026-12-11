"""Tests for the isolated E2 intelligence gateway foundation."""

import asyncio
import traceback

import pytest
from pydantic import ValidationError

from app.intelligence.contracts import (
    GenerationRequest,
    GenerationResponse,
    ProviderCapabilities,
)
from app.intelligence.gateway import (
    IntelligenceGateway,
    ProviderError,
    ProviderErrorCategory,
    normalize_provider_error,
)
from app.intelligence.providers.mock import MockIntelligenceProvider


def test_generation_contracts_validate_and_reject_unknown_fields():
    request = GenerationRequest(task="extract", input="Project details")
    response = GenerationResponse(
        output="result",
        provider="test",
        is_mock=False,
    )

    assert request.task == "extract"
    assert response.usage is None
    with pytest.raises(ValidationError):
        GenerationRequest(task=" ", input="Project details")
    with pytest.raises(ValidationError):
        GenerationRequest(task="extract", input="details", unexpected=True)
    with pytest.raises(ValidationError):
        GenerationResponse(
            output="result",
            provider="test",
            is_mock="false",
        )


def test_mock_provider_is_deterministic_and_identifiably_mock():
    provider = MockIntelligenceProvider()
    gateway = IntelligenceGateway(provider)
    request = GenerationRequest(task="extract", input="Project details")
    first = asyncio.run(gateway.generate(request))
    second = asyncio.run(gateway.generate(request))

    assert first == second
    assert first.provider == "mock"
    assert first.is_mock is True
    assert first.output.startswith("[MOCK]")
    assert provider.capabilities.is_mock is True
    assert provider.capabilities.structured_output is False
    assert provider.capabilities.tool_calling is False
    assert provider.capabilities.usage_reporting is False


def test_gateway_exposes_injected_provider_capabilities():
    class CapabilityProvider:
        name = "capability-test"
        capabilities = ProviderCapabilities(
            structured_output=True,
            usage_reporting=True,
        )

        async def generate(self, request):
            return GenerationResponse(
                output="result",
                provider=self.name,
                is_mock=False,
            )

    gateway = IntelligenceGateway(CapabilityProvider())

    assert gateway.provider_name == "capability-test"
    assert gateway.capabilities.structured_output is True
    assert gateway.capabilities.usage_reporting is True
    assert gateway.capabilities.tool_calling is False


def test_gateway_rejects_a_response_with_mismatched_origin():
    class MislabelledProvider:
        name = "live-provider"
        capabilities = ProviderCapabilities()

        async def generate(self, request):
            return GenerationResponse(
                output="not from the declared provider",
                provider="mock",
                is_mock=True,
            )

    gateway = IntelligenceGateway(MislabelledProvider())
    request = GenerationRequest(task="extract", input="Project details")

    with pytest.raises(ProviderError) as error:
        asyncio.run(gateway.generate(request))

    assert error.value.category is ProviderErrorCategory.INVALID_RESPONSE
    assert error.value.retryable is False


def test_gateway_sanitizes_provider_failures_without_hiding_programming_errors():
    sensitive_message = "authorization=secret-token; prompt=private project details"

    class FailingProvider:
        name = "failing-provider"
        capabilities = ProviderCapabilities()

        async def generate(self, request):
            raise ConnectionError(sensitive_message)

    gateway = IntelligenceGateway(FailingProvider())
    request = GenerationRequest(task="extract", input="Project details")

    with pytest.raises(ProviderError) as error:
        asyncio.run(gateway.generate(request))

    assert str(error.value) == "The provider could not be reached."
    assert error.value.category is ProviderErrorCategory.UNAVAILABLE
    assert error.value.retryable is True
    assert error.value.source_type == "ConnectionError"
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__ is True
    assert sensitive_message not in "".join(traceback.format_exception(error.value))
    assert sensitive_message not in repr(error.value)

    class BuggyProvider:
        name = "buggy-provider"
        capabilities = ProviderCapabilities()

        async def generate(self, request):
            raise ValueError("programming error")

    with pytest.raises(ValueError, match="programming error"):
        asyncio.run(
            IntelligenceGateway(BuggyProvider()).generate(request)
        )


def test_gateway_sanitizes_chained_already_normalized_provider_errors():
    sensitive_message = "provider response contained private request data"

    class FailingProvider:
        name = "failing-provider"
        capabilities = ProviderCapabilities()

        async def generate(self, request):
            try:
                raise RuntimeError(sensitive_message)
            except RuntimeError as cause:
                raise ProviderError(
                    ProviderErrorCategory.RATE_LIMIT,
                    retryable=True,
                ) from cause

    request = GenerationRequest(task="extract", input="Project details")

    with pytest.raises(ProviderError) as error:
        asyncio.run(IntelligenceGateway(FailingProvider()).generate(request))

    assert str(error.value) == "The provider rate limit was reached."
    assert error.value.category is ProviderErrorCategory.RATE_LIMIT
    assert error.value.retryable is True
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__ is True
    assert sensitive_message not in "".join(traceback.format_exception(error.value))


@pytest.mark.parametrize(
    ("error", "category", "retryable"),
    [
        (TimeoutError(), ProviderErrorCategory.TIMEOUT, True),
        (ConnectionError(), ProviderErrorCategory.UNAVAILABLE, True),
    ],
)
def test_provider_errors_are_normalized(error, category, retryable):
    normalized = normalize_provider_error(error)

    assert normalized.category is category
    assert normalized.retryable is retryable


def test_explicit_provider_error_keeps_its_category_and_retryability():
    error = ProviderError(
        ProviderErrorCategory.RATE_LIMIT,
        retryable=True,
    )
    normalized = normalize_provider_error(error)

    assert normalized is not error
    assert normalized.category is error.category
    assert normalized.retryable is error.retryable
    assert str(normalized) == "The provider rate limit was reached."
