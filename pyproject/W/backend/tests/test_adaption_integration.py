"""Optional live Adaption API integration test."""

import asyncio
import os

import pytest

from app.services.ai_analysis import AIAnalysisDraft
from app.services.ai_provider import AdaptionAIProvider


_API_KEY = os.environ.get("ADAPTION_API_KEY")
_MODEL = os.environ.get("ADAPTION_MODEL")


@pytest.mark.skipif(
    not (_API_KEY and _MODEL),
    reason="ADAPTION_API_KEY and ADAPTION_MODEL are required for live integration.",
)
def test_live_adaption_provider_returns_validated_analysis():
    provider = AdaptionAIProvider(
        api_key=_API_KEY,
        model=_MODEL,
        timeout_seconds=30,
    )
    draft = asyncio.run(
        provider.analyze(
            "Please build a one-page website with a contact form.",
            "website",
        )
    )

    assert isinstance(draft, AIAnalysisDraft)
    assert draft.confirmed
