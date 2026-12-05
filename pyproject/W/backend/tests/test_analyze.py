"""Analyze endpoint and deterministic brief generation tests."""

import pytest

from app.services.ai_analysis import AIAnalysisDraft
from app.services.ai_provider import (
    AIProviderError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
)


def test_analyze_returns_verified_facts_preset_missing_and_channel_formats(client):
    response = client.post(
        "/api/analyze",
        json={
            "original_text": "Please build a modern website with a contact page.",
            "preset": "website",
        },
    )

    assert response.status_code == 200
    assert response.headers["x-analysis-source"] == "deterministic_fallback"
    result = response.json()
    assert result["original_text"] == "Please build a modern website with a contact page."
    assert result["confirmed"][0]["quote_verified"] is True
    quote = result["confirmed"][0]
    assert result["original_text"][quote["start_index"]:quote["end_index"]] == quote["quote"]
    assert result["unclear"][0]["phrase"] == "modern"
    assert "Pages and page hierarchy" in result["missing"]
    assert "To be confirmed" in result["draft_brief"]["text"]
    assert result["draft_brief"]["email_text"].startswith("Subject:")
    assert result["draft_brief"]["whatsapp_text"]
    assert result["client_questions"][0]["email_text"]
    assert result["client_questions"][0]["whatsapp_text"]


def test_analyze_rejects_unknown_preset_and_empty_text(client):
    assert client.post("/api/analyze", json={"original_text": "Build it", "preset": "unknown"}).status_code == 422
    assert client.post("/api/analyze", json={"original_text": ""}).status_code == 422


def test_stream_endpoint_emits_server_sent_events(client):
    response = client.post(
        "/api/analyze/stream",
        json={"original_text": "Create a simple landing page.", "preset": "website"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in response.text
    assert '"analysis_source": "deterministic_fallback"' in response.text
    assert "event: result" in response.text
    assert "event: done" in response.text


def test_unresolved_request_does_not_invent_confirmed_facts(client):
    response = client.post(
        "/api/analyze",
        json={"original_text": "We want something modern.", "preset": "general"},
    )
    result = response.json()

    assert response.status_code == 200
    assert result["confirmed"] == []
    assert result["deliverables_checklist"][0]["status"] == "to_be_confirmed"
    assert "To be confirmed" in result["draft_brief"]["text"]


def test_missing_decisions_are_removed_when_the_request_states_them(client):
    response = client.post(
        "/api/analyze",
        json={
            "original_text": (
                "Build a website. Pages are Home and Contact. We will provide copy. "
                "Budget: $5000. Deadline: 2027-02-01. "
                "Acceptance criteria: all links work."
            ),
            "preset": "website",
        },
    )

    assert response.status_code == 200
    missing = response.json()["missing"]
    assert "Pages and page hierarchy" not in missing
    assert "Content and copy ownership" not in missing
    assert "Budget or budget range" not in missing
    assert "Deadline and milestones" not in missing
    assert "Acceptance criteria" not in missing
    assert "Required integrations and functionality" in missing


def test_ai_analysis_uses_model_output_and_only_trusts_verified_source_text(
    client,
    monkeypatch,
):
    class StubAdaptionProvider:
        name = "adaption"
        configured = True

        async def analyze(self, original_text, preset):
            return AIAnalysisDraft.model_validate(
                {
                    "confirmed": [
                        {"detail": "Build a website", "quote": "Build a website"},
                        {
                            "detail": "Add online payments",
                            "quote": "Add online payments",
                        },
                        {"detail": "modern look", "quote": "Build a website"},
                    ],
                    "unclear": [
                        {
                            "phrase": "modern",
                            "quote": "modern",
                            "reason": "The desired visual style is not specified.",
                        }
                    ],
                    "missing": ["Launch date"],
                }
            )

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: StubAdaptionProvider())
    response = client.post(
        "/api/analyze",
        json={
            "original_text": "Build a website with a modern look.",
            "preset": "website",
        },
    )

    assert response.status_code == 200
    assert response.headers["x-analysis-source"] == "adaption"
    result = response.json()
    assert result["confirmed"][0]["quote_verified"] is True
    assert result["confirmed"][1]["quote_verified"] is False
    assert result["confirmed"][2]["quote_verified"] is False
    assert "Build a website" in result["draft_brief"]["text"]
    assert "Add online payments" not in result["draft_brief"]["text"]
    assert "modern look" not in result["draft_brief"]["text"]
    assert result["missing"] == ["Launch date"]
    assert result["unclear"][0]["quote_verified"] is True


@pytest.mark.parametrize(
    ("provider_error", "expected_status"),
    [
        (AIProviderRateLimitError("rate limited"), 429),
        (AIProviderTimeoutError("timed out"), 504),
        (AIProviderUpstreamError("invalid output"), 502),
        (AIProviderError("unavailable"), 503),
    ],
)
def test_analysis_maps_provider_failures_to_explicit_http_statuses(
    client,
    monkeypatch,
    provider_error,
    expected_status,
):
    class FailingProvider:
        name = "adaption"
        configured = True

        async def analyze(self, original_text, preset):
            raise provider_error

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: FailingProvider())
    response = client.post(
        "/api/analyze",
        json={"original_text": "Build a website.", "preset": "website"},
    )

    assert response.status_code == expected_status


def test_stream_reports_provider_rate_limit_as_an_error_event(client, monkeypatch):
    class RateLimitedProvider:
        name = "adaption"
        configured = True

        async def analyze(self, original_text, preset):
            raise AIProviderRateLimitError("rate limited")

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: RateLimitedProvider())
    response = client.post(
        "/api/analyze/stream",
        json={"original_text": "Build a website.", "preset": "website"},
    )

    assert response.status_code == 200
    assert "event: status" in response.text
    assert "event: error" in response.text
    assert "provider_rate_limited" in response.text
