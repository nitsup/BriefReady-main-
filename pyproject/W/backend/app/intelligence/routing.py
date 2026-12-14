"""Versioned, provider-neutral model registry and deterministic routing."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Literal, Mapping

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

from app.intelligence.contracts import _ContractModel, ProviderCapabilities


class ModelRole(str, Enum):
    FAST = "fast"
    REASONING = "reasoning"
    DOCUMENT = "document"
    SPECIALIZED = "specialized"


class PrivacyClass(str, Enum):
    USER_PRIVATE = "user_private"
    PROJECT_PRIVATE = "project_private"
    PUBLIC = "public"


class InputModality(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"


QualityDimension = Literal[
    "task_understanding",
    "factual_grounding",
    "uncertainty_handling",
    "question_utility",
    "evidence_accuracy",
    "context_retention",
    "correction_handling",
    "recommendation_usefulness",
    "action_correctness",
]


class BenchmarkScore(_ContractModel):
    """One task-role and evaluation-dimension score on the reviewed rubric."""

    role: ModelRole
    dimension: QualityDimension
    corpus_version: StrictStr = Field(min_length=1, max_length=100)
    score: StrictFloat = Field(ge=0, le=5)


class QualityThreshold(_ContractModel):
    """Explicit, versioned minimum for one task-quality dimension."""

    dimension: QualityDimension
    minimum_score: StrictFloat = Field(ge=0, le=5)


class VerifiedPricing(_ContractModel):
    """Verified USD pricing for one million input/output tokens."""

    input_usd_per_million: Decimal = Field(ge=0)
    output_usd_per_million: Decimal = Field(ge=0)
    verified_at: datetime
    source_reference: StrictStr = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def verification_time_is_aware(self) -> "VerifiedPricing":
        if self.verified_at.tzinfo is None or self.verified_at.utcoffset() is None:
            raise ValueError("Pricing verification timestamps must include a timezone.")
        return self


class ModelCandidate(_ContractModel):
    """Reviewed metadata for one provider/model combination."""

    candidate_id: StrictStr = Field(min_length=1, max_length=100)
    provider: StrictStr = Field(min_length=1, max_length=100)
    model: StrictStr = Field(min_length=1, max_length=200)
    review_status: Literal["candidate", "approved", "rejected"]
    roles: frozenset[ModelRole] = Field(min_length=1)
    input_modalities: frozenset[InputModality] = Field(min_length=1)
    privacy_classes: frozenset[PrivacyClass] = Field(min_length=1)
    context_window_tokens: StrictInt = Field(gt=0)
    max_output_tokens: StrictInt = Field(gt=0)
    capabilities: ProviderCapabilities
    is_mock: StrictBool
    benchmark_scores: tuple[BenchmarkScore, ...] = Field(default=(), max_length=500)
    latency_p95_ms: StrictInt | None = Field(default=None, gt=0)
    pricing: VerifiedPricing | None = None

    @model_validator(mode="after")
    def benchmark_dimensions_are_unique(self) -> "ModelCandidate":
        dimensions = [
            (score.role, score.dimension, score.corpus_version)
            for score in self.benchmark_scores
        ]
        if len(dimensions) != len(set(dimensions)):
            raise ValueError("Benchmark scores must be unique per role and corpus.")
        if any(score.role not in self.roles for score in self.benchmark_scores):
            raise ValueError("Benchmark scores must match a supported candidate role.")
        if self.is_mock and self.pricing is not None:
            raise ValueError("Mock providers cannot declare provider pricing.")
        if self.is_mock != self.capabilities.is_mock:
            raise ValueError("Mock status must match the provider capabilities.")
        return self


class ModelRegistry(_ContractModel):
    """Immutable, explicitly versioned candidates reviewed for routing."""

    version: StrictInt = Field(gt=0)
    candidates: tuple[ModelCandidate, ...] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def candidate_ids_are_unique(self) -> "ModelRegistry":
        ids = [candidate.candidate_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("Model candidate IDs must be unique within a registry.")
        return self


class ModelRoutingPolicy(_ContractModel):
    """Immutable routing rules tied to one reviewed registry version."""

    version: StrictInt = Field(gt=0)
    registry_version: StrictInt = Field(gt=0)
    quality_thresholds: tuple[QualityThreshold, ...] = Field(
        min_length=1,
        max_length=9,
    )
    maximum_latency_p95_ms: StrictInt | None = Field(default=None, gt=0)
    allow_paid_providers: Literal[False] = False

    @model_validator(mode="after")
    def quality_dimensions_are_unique(self) -> "ModelRoutingPolicy":
        dimensions = [threshold.dimension for threshold in self.quality_thresholds]
        if len(dimensions) != len(set(dimensions)):
            raise ValueError("Quality thresholds must be unique per dimension.")
        return self


class ModelRouteRequest(_ContractModel):
    """Task requirements used to select a candidate without invoking it."""

    role: ModelRole
    benchmark_corpus_version: StrictStr = Field(min_length=1, max_length=100)
    quality_dimensions: tuple[QualityDimension, ...] = Field(
        min_length=1,
        max_length=9,
    )
    privacy_class: PrivacyClass
    estimated_input_tokens: StrictInt = Field(ge=0)
    max_output_tokens: StrictInt = Field(gt=0)
    input_modalities: frozenset[InputModality] = Field(min_length=1)
    require_structured_output: StrictBool = False


class RoutingError(ValueError):
    """Safe, stable routing failure that does not expose provider details."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _estimated_cost(
    candidate: ModelCandidate,
    request: ModelRouteRequest,
) -> Decimal:
    if candidate.is_mock:
        return Decimal(0)
    if candidate.pricing is None:
        return Decimal("Infinity")
    return (
        Decimal(request.estimated_input_tokens)
        * candidate.pricing.input_usd_per_million
        + Decimal(request.max_output_tokens)
        * candidate.pricing.output_usd_per_million
    ) / Decimal(1_000_000)


def select_model_candidate(
    registry: ModelRegistry,
    policy: ModelRoutingPolicy,
    request: ModelRouteRequest,
    provider_availability: Mapping[str, bool],
) -> ModelCandidate:
    """Choose the best eligible, available candidate using stable tie-breaks."""
    if policy.registry_version != registry.version:
        raise RoutingError("routing_policy_registry_mismatch")
    thresholds = {
        threshold.dimension: threshold.minimum_score
        for threshold in policy.quality_thresholds
    }
    if not set(request.quality_dimensions).issubset(thresholds):
        raise RoutingError("quality_threshold_missing")

    eligible: list[ModelCandidate] = []
    for candidate in registry.candidates:
        if candidate.review_status != "approved":
            continue
        if candidate.provider not in provider_availability:
            continue
        if not provider_availability[candidate.provider]:
            continue
        if request.role not in candidate.roles:
            continue
        if request.privacy_class not in candidate.privacy_classes:
            continue
        if not request.input_modalities.issubset(candidate.input_modalities):
            continue
        if (
            request.estimated_input_tokens + request.max_output_tokens
            > candidate.context_window_tokens
        ):
            continue
        if request.max_output_tokens > candidate.max_output_tokens:
            continue
        if (
            request.require_structured_output
            and not candidate.capabilities.structured_output
        ):
            continue
        scores = {
            score.dimension: score.score
            for score in candidate.benchmark_scores
            if score.role == request.role
            and score.corpus_version == request.benchmark_corpus_version
        }
        if not all(dimension in scores for dimension in request.quality_dimensions):
            continue
        if any(
            scores[dimension] < thresholds[dimension]
            for dimension in request.quality_dimensions
        ):
            continue
        if (
            policy.maximum_latency_p95_ms is not None
            and (
                candidate.latency_p95_ms is None
                or candidate.latency_p95_ms > policy.maximum_latency_p95_ms
            )
        ):
            continue
        if not candidate.is_mock and not policy.allow_paid_providers:
            continue
        if not candidate.is_mock and candidate.pricing is None:
            continue
        eligible.append(candidate)

    if not eligible:
        raise RoutingError("no_eligible_model")

    def sort_key(
        candidate: ModelCandidate,
    ) -> tuple[float | int | Decimal | str, ...]:
        scores = {
            score.dimension: score.score
            for score in candidate.benchmark_scores
            if score.role == request.role
            and score.corpus_version == request.benchmark_corpus_version
        }
        quality_vector = tuple(
            -scores[dimension] for dimension in request.quality_dimensions
        )
        latency = (
            candidate.latency_p95_ms
            if candidate.latency_p95_ms is not None
            else 2**63 - 1
        )
        return (
            *quality_vector,
            latency,
            _estimated_cost(candidate, request),
            candidate.candidate_id,
        )

    return min(eligible, key=sort_key)
