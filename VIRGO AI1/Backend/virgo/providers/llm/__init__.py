"""Public local language-model providers."""

from virgo.contracts.models import LLMRequest, LLMResponse, LLMStreamChunk
from virgo.contracts.protocols import LLMProviderProtocol
from virgo.providers.llm.virgo_slm_provider import (
    DEFAULT_VIRGO_SLM_ARTIFACT,
    DEFAULT_VIRGO_SLM_MODEL,
    VIRGO_SLM_PROVIDER_NAME,
    VirgoSLMProvider,
)

__all__ = (
    "DEFAULT_VIRGO_SLM_ARTIFACT",
    "DEFAULT_VIRGO_SLM_MODEL",
    "LLMProviderProtocol",
    "LLMRequest",
    "LLMResponse",
    "LLMStreamChunk",
    "VIRGO_SLM_PROVIDER_NAME",
    "VirgoSLMProvider",
)
