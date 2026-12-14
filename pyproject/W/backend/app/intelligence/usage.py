"""Durable provider-usage and budget contract types."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, StrictStr, model_validator

from app.intelligence.contracts import _ContractModel


class BudgetPolicy(_ContractModel):
    """Current paid-provider caps, measured in USD per UTC calendar month."""

    period: Literal["utc_calendar_month"] = "utc_calendar_month"
    per_user_monthly_usd: Decimal = Decimal("0")
    global_monthly_usd: Decimal = Decimal("0")

    @model_validator(mode="after")
    def budgets_are_nonnegative(self) -> "BudgetPolicy":
        if self.per_user_monthly_usd < 0 or self.global_monthly_usd < 0:
            raise ValueError("Budget limits cannot be negative.")
        return self


class UsageReservation(_ContractModel):
    """An atomic, expiring reservation against a known USD estimate."""

    id: UUID
    task_id: UUID
    attempt_number: StrictInt = Field(ge=1)
    user_id: UUID
    amount_usd: Decimal = Field(gt=0)
    period_start: date
    period_end: date
    created_at: datetime
    expires_at: datetime
    status: Literal["reserved", "settled", "released", "expired"]

    @model_validator(mode="after")
    def reservation_window_is_valid(self) -> "UsageReservation":
        for value in (self.created_at, self.expires_at):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Reservation timestamps must include a timezone.")
        if self.expires_at <= self.created_at:
            raise ValueError("Reservation expiry must follow its creation.")
        if self.period_end <= self.period_start:
            raise ValueError("Budget period end must follow its start.")
        return self


class ProviderAttemptUsage(_ContractModel):
    """Usage state for one provider attempt; absent measurements remain unknown."""

    task_id: UUID
    attempt_number: StrictInt = Field(ge=1)
    user_id: UUID
    provider: StrictStr = Field(min_length=1, max_length=100)
    model: StrictStr | None = Field(default=None, max_length=200)
    request_id: StrictStr | None = Field(default=None, max_length=200)
    status: Literal[
        "reserved",
        "pending",
        "reported",
        "estimated",
        "unknown",
        "reconciled",
        "failed_before_dispatch",
    ]
    input_tokens: StrictInt | None = Field(default=None, ge=0)
    output_tokens: StrictInt | None = Field(default=None, ge=0)
    cost_amount: Decimal | None = Field(default=None, ge=0)
    cost_unit: Literal["usd", "provider_credit"] | None = None
    observed_at: datetime
    reconciled_at: datetime | None = None

    @model_validator(mode="after")
    def usage_state_is_explicit(self) -> "ProviderAttemptUsage":
        timestamps = [self.observed_at]
        if self.reconciled_at is not None:
            timestamps.append(self.reconciled_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise ValueError("Usage timestamps must include a timezone.")
        if (self.cost_amount is None) != (self.cost_unit is None):
            raise ValueError("Cost amount and unit must be supplied together.")
        if self.status == "failed_before_dispatch" and any(
            value is not None
            for value in (
                self.input_tokens,
                self.output_tokens,
                self.cost_amount,
            )
        ):
            raise ValueError(
                "A pre-dispatch failure cannot report provider usage values."
            )
        if self.status == "reconciled" and self.reconciled_at is None:
            raise ValueError("Reconciled usage requires a reconciliation timestamp.")
        if self.status != "reconciled" and self.reconciled_at is not None:
            raise ValueError("Only reconciled usage may have a reconciliation timestamp.")
        return self
