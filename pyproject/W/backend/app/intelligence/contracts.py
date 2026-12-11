"""Typed contracts shared by intelligence providers."""

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr


class _ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )


class GenerationRequest(_ContractModel):
    """A single provider-neutral generation request."""

    task: StrictStr = Field(min_length=1, max_length=100)
    input: StrictStr = Field(min_length=1)
    max_output_tokens: StrictInt | None = Field(default=None, ge=1)


class ProviderUsage(_ContractModel):
    """Usage values reported by a provider, when available."""

    input_tokens: StrictInt | None = Field(default=None, ge=0)
    output_tokens: StrictInt | None = Field(default=None, ge=0)


class GenerationResponse(_ContractModel):
    """Provider output and its explicit origin metadata."""

    output: StrictStr = Field(min_length=1)
    provider: StrictStr = Field(min_length=1)
    model: StrictStr | None = None
    is_mock: StrictBool
    usage: ProviderUsage | None = None


class ProviderCapabilities(_ContractModel):
    """Capabilities declared by a provider implementation."""

    structured_output: StrictBool = False
    tool_calling: StrictBool = False
    cancellation: StrictBool = False
    usage_reporting: StrictBool = False
    is_mock: StrictBool = False
