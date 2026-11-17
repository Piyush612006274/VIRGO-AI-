"""Local model acceptance; skips cleanly when optional weights are absent."""
from pathlib import Path

import pytest

from virgo.capabilities.learning.onnx_embedder import ONNXSentenceEmbedder
from virgo.contracts.models import LLMRequest
from virgo.providers.llm.virgo_slm_provider import VirgoSLMProvider


MODELS = Path(__file__).resolve().parents[2] / "Database" / "models"


@pytest.mark.skipif(not (MODELS / "action-embedder/manifest.json").is_file(),
                    reason="Optional action embedder is not installed")
def test_real_quantized_action_embeddings(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    encoder = ONNXSentenceEmbedder(MODELS / "action-embedder")
    vectors = encoder.encode(["search the web", "open a website"])
    assert vectors.shape == (2, 384)
    assert abs(float(vectors[0] @ vectors[0]) - 1.0) < 0.001


@pytest.mark.skipif(not (MODELS / "virgo-slm/manifest.json").is_file(),
                    reason="Optional local generative SLM is not installed")
def test_real_local_slm_generates_offline(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    provider = VirgoSLMProvider(MODELS / "virgo-slm")
    assert provider.model_name in provider.list_models()
    result = provider.generate(LLMRequest(
        prompt="Say hello in one short sentence.", model=provider.model_name,
        max_tokens=24, temperature=0.0,
    ))
    assert result.completed and result.text.strip()
    assert result.provider == "virgo-slm"
