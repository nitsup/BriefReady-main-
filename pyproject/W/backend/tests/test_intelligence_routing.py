"""Tests for versioned candidate selection and safe routing gates."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.intelligence.contracts import ProviderCapabilities
from app.intelligence.routing import (
    BenchmarkScore,
    InputModality,
    ModelCandidate,
    ModelRegistry,
    ModelRole,
    ModelRouteRequest,
    ModelRoutingPolicy,
    PrivacyClass,
    QualityThreshold,
    RoutingError,
    VerifiedPricing,
    select_model_candidate,
)


def _candidate(
    candidate_id: str,
    *,
    understanding: float | None = 4.0,
    grounding: float | None = 4.0,
    mock: bool = True,
    structured: bool = True,
    pricing: VerifiedPricing | None = None,
    review_status: str = "approved",
    privacy_classes: frozenset[PrivacyClass] | None = None,
) -> ModelCandidate:
    return ModelCandidate(
        candidate_id=candidate_id,
        provider="test-provider",
        model=candidate_id,
        review_status=review_status,
        roles=frozenset({ModelRole.REASONING}),
        input_modalities=frozenset({InputModality.TEXT}),
        privacy_classes=privacy_classes
        or frozenset({PrivacyClass.PROJECT_PRIVATE}),
        context_window_tokens=4096,
        max_output_tokens=1024,
        capabilities=ProviderCapabilities(
            structured_output=structured,
            is_mock=mock,
        ),
        is_mock=mock,
        benchmark_scores=tuple(
            score
            for score in (
                BenchmarkScore(
                    role=ModelRole.REASONING,
                    dimension="task_understanding",
                    corpus_version="eval-v1",
                    score=understanding,
                )
                if understanding is not None
                else None,
                BenchmarkScore(
                    role=ModelRole.REASONING,
                    dimension="factual_grounding",
                    corpus_version="eval-v1",
                    score=grounding,
                )
                if grounding is not None
                else None,
            )
            if score is not None
        ),
        latency_p95_ms=500,
        pricing=pricing,
    )


def _request() -> ModelRouteRequest:
    return ModelRouteRequest(
        role=ModelRole.REASONING,
        benchmark_corpus_version="eval-v1",
        quality_dimensions=("task_understanding", "factual_grounding"),
        privacy_class=PrivacyClass.PROJECT_PRIVATE,
        estimated_input_tokens=500,
        max_output_tokens=500,
        input_modalities=frozenset({InputModality.TEXT}),
        require_structured_output=True,
    )


def _policy(version: int, registry_version: int) -> ModelRoutingPolicy:
    return ModelRoutingPolicy(
        version=version,
        registry_version=registry_version,
        quality_thresholds=(
            QualityThreshold(
                dimension="task_understanding",
                minimum_score=3.0,
            ),
            QualityThreshold(
                dimension="factual_grounding",
                minimum_score=4.0,
            ),
        ),
    )


def test_router_selects_best_available_eligible_candidate():
    registry = ModelRegistry(
        version=3,
        candidates=(
            _candidate("lower-quality", understanding=3.8, grounding=3.9),
            _candidate("higher-quality", understanding=4.2, grounding=4.1),
        ),
    )
    policy = _policy(version=2, registry_version=3)

    selected = select_model_candidate(
        registry,
        policy,
        _request(),
        {"test-provider": True},
    )

    assert selected.candidate_id == "higher-quality"


def test_router_fails_closed_for_stale_policy_and_unverified_paid_cost():
    registry = ModelRegistry(
        version=3,
        candidates=(
            _candidate(
                "paid-unknown-price",
                mock=False,
                pricing=None,
            ),
        ),
    )
    policy = _policy(version=2, registry_version=3)

    with pytest.raises(RoutingError, match="no_eligible_model"):
        select_model_candidate(registry, policy, _request(), {"test-provider": True})

    with pytest.raises(ValidationError):
        ModelRoutingPolicy(
            version=2,
            registry_version=3,
            quality_thresholds=_policy(2, 3).quality_thresholds,
            allow_paid_providers=True,
        )

    with pytest.raises(RoutingError, match="routing_policy_registry_mismatch"):
        select_model_candidate(
            registry,
            _policy(version=2, registry_version=2),
            _request(),
            {"test-provider": True},
        )


def test_router_obeys_availability_privacy_and_structured_output_gates():
    registry = ModelRegistry(
        version=1,
        candidates=(
            _candidate(
                "not-private",
                privacy_classes=frozenset({PrivacyClass.PUBLIC}),
            ),
            _candidate("not-structured", structured=False),
        ),
    )
    with pytest.raises(RoutingError, match="no_eligible_model"):
        select_model_candidate(
            registry,
            _policy(version=1, registry_version=1),
            _request(),
            {"test-provider": False},
        )


def test_unknown_benchmark_metadata_and_unreviewed_candidate_are_rejected():
    registry = ModelRegistry(
        version=1,
        candidates=(
            _candidate("partial-benchmark", grounding=None),
        ),
    )
    with pytest.raises(RoutingError, match="no_eligible_model"):
        select_model_candidate(
            registry,
            _policy(version=1, registry_version=1),
            _request(),
            {"test-provider": True},
        )

    unreviewed_registry = ModelRegistry(
        version=1,
        candidates=(_candidate("not-reviewed", review_status="candidate"),),
    )
    with pytest.raises(RoutingError, match="no_eligible_model"):
        select_model_candidate(
            unreviewed_registry,
            _policy(version=1, registry_version=1),
            _request(),
            {"test-provider": True},
        )


def test_verified_pricing_preserves_exact_decimal_values():
    pricing = VerifiedPricing(
        input_usd_per_million=Decimal("0.125"),
        output_usd_per_million=Decimal("0.25"),
        verified_at="2026-02-01T00:00:00Z",
        source_reference="provider pricing record",
    )
    candidate = _candidate("priced", mock=False, pricing=pricing)

    assert candidate.pricing is not None
    assert candidate.pricing.input_usd_per_million == Decimal("0.125")
