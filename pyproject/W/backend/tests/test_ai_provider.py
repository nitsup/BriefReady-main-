"""Tests for the Adaption SDK provider adapter."""

import asyncio
import json
from types import SimpleNamespace

import adaption
import pytest

from app.services.ai_provider import (
    AIProviderError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
    AdaptionAIProvider,
)


class FakeResponses:
    def __init__(self, result):
        self.result = result
        self.params = None

    async def create(self, **params):
        self.params = params
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    def __init__(self, response):
        self.responses = FakeResponses(response)
        self.entered = False
        self.exited = False

    async def __aenter__(self):
        self.entered = True
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        self.exited = True


def _run_provider(monkeypatch, response):
    client = FakeClient(response)

    def fake_client_factory(**kwargs):
        assert kwargs["api_key"] == "test-key"
        assert kwargs["timeout"] == 12
        return client

    monkeypatch.setattr(adaption, "AsyncAdaption", fake_client_factory)
    provider = AdaptionAIProvider(
        api_key="test-key",
        model="account-selected-model",
        timeout_seconds=12,
    )
    return asyncio.run(provider.analyze("Build a website.", "website")), client


def test_adaption_uses_documented_responses_api_and_validates_json(monkeypatch):
    content = {
        "confirmed": [
            {"detail": "Build a website.", "quote": "Build a website."},
        ],
        "unclear": [],
        "missing": ["Budget"],
    }
    draft, client = _run_provider(
        monkeypatch,
        SimpleNamespace(status="completed", output_text=json.dumps(content)),
    )

    assert draft.confirmed[0].detail == "Build a website."
    assert draft.missing == ["Budget"]
    assert client.entered and client.exited
    assert client.responses.params["model"] == "account-selected-model"
    assert client.responses.params["store"] is False
    assert client.responses.params["input"] == json.dumps(
        {"original_text": "Build a website.", "preset": "website"},
        ensure_ascii=False,
    )


@pytest.mark.parametrize(
    "response",
    [
        SimpleNamespace(status="completed", output_text="not JSON"),
        SimpleNamespace(status="failed", output_text="{}"),
        SimpleNamespace(status="completed", output_text='{"confirmed": []}'),
    ],
)
def test_adaption_rejects_malformed_or_incomplete_output(monkeypatch, response):
    with pytest.raises(AIProviderUpstreamError):
        _run_provider(monkeypatch, response)


def test_adaption_rate_limit_is_explicit_and_preserves_retry_after(monkeypatch):
    class FakeRateLimitError(Exception):
        response = SimpleNamespace(headers={"retry-after": "9"})

    monkeypatch.setattr(adaption, "RateLimitError", FakeRateLimitError)
    with pytest.raises(AIProviderRateLimitError) as error:
        _run_provider(monkeypatch, FakeRateLimitError())

    assert error.value.retry_after == "9"


def test_adaption_timeout_and_api_failures_are_explicit(monkeypatch):
    class FakeTimeoutError(Exception):
        pass

    class FakeStatusError(Exception):
        status_code = 502

    monkeypatch.setattr(adaption, "APITimeoutError", FakeTimeoutError)
    with pytest.raises(AIProviderTimeoutError):
        _run_provider(monkeypatch, FakeTimeoutError())

    monkeypatch.setattr(adaption, "APIStatusError", FakeStatusError)
    with pytest.raises(AIProviderError, match="HTTP 502"):
        _run_provider(monkeypatch, FakeStatusError())

    class FakeConnectionError(Exception):
        pass

    monkeypatch.setattr(adaption, "APIConnectionError", FakeConnectionError)
    with pytest.raises(AIProviderError, match="could not be reached"):
        _run_provider(monkeypatch, FakeConnectionError())
