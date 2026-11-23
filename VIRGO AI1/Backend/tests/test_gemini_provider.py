import io
import json
from threading import Event
from urllib.error import HTTPError

import pytest

from virgo.contracts.errors import ProviderUnavailableError
from virgo.contracts.models import LLMRequest, LLMStreamChunk
from virgo.providers.llm.gemini_provider import GeminiLLMProvider


def test_stream_preserves_unicode_and_omits_thoughts(monkeypatch):
    provider = GeminiLLMProvider()
    data = (
        'data: {"candidates":[{"content":{"parts":['
        '{"text":"private reasoning","thought":true},{"text":"नमस्ते"}]}}]}\n\n'
        'data: {"candidates":[{"finishReason":"STOP"}]}\n\n'
    ).encode()
    monkeypatch.setattr(provider, "_open", lambda *args: io.BytesIO(data))
    chunks = list(provider.stream(LLMRequest(prompt="hello", model=provider.model)))
    assert "".join(c.text_delta for c in chunks) == "नमस्ते"
    assert chunks[-1].done


def test_cancelled_request_does_not_connect(monkeypatch):
    provider = GeminiLLMProvider()
    cancel = Event()
    cancel.set()
    monkeypatch.setattr(
        provider, "_open", lambda *args: pytest.fail("Unexpected request")
    )
    assert (
        list(provider.stream(LLMRequest(prompt="hello", model=provider.model), cancel))
        == []
    )


def test_quota_failure_does_not_expose_secret(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-for-test")
    provider = GeminiLLMProvider()

    def fail(*args, **kwargs):
        raise HTTPError("https://example.test", 429, "secret-for-test", {}, None)

    monkeypatch.setattr("virgo.providers.llm.gemini_provider.urlopen", fail)
    with pytest.raises(ProviderUnavailableError) as error:
        provider.health_check()
    assert "quota" in str(error.value)
    assert "secret-for-test" not in str(error.value)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (400, b'{"error":{"message":"API key not valid. Please pass a valid API key."}}', "API key is invalid"),
        (404, b'{"error":{"message":"model not found"}}', "model 'gemini-3-flash-preview' is unavailable"),
        (403, b'{"error":{"message":"permission denied"}}', "access is denied"),
        (429, b'{"error":{"message":"quota exceeded"}}', "quota or rate limit"),
    ],
)
def test_provider_errors_are_actionable_without_raw_response(monkeypatch, status, body, expected):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-for-test")
    provider = GeminiLLMProvider()

    def fail(*args, **kwargs):
        raise HTTPError("https://example.test", status, "failed", {}, io.BytesIO(body))

    monkeypatch.setattr("virgo.providers.llm.gemini_provider.urlopen", fail)
    with pytest.raises(ProviderUnavailableError) as error:
        provider.health_check()
    assert expected.casefold() in str(error.value).casefold()
    assert "secret-for-test" not in str(error.value)
    assert "API key not valid" not in str(error.value)


def test_missing_key_fails_explicitly_without_network(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    provider = GeminiLLMProvider()
    monkeypatch.setattr(
        "virgo.providers.llm.gemini_provider.urlopen",
        lambda *args, **kwargs: pytest.fail("Network must not be called"),
    )
    with pytest.raises(ProviderUnavailableError, match="GEMINI_API_KEY is missing"):
        provider.health_check()


def test_transient_503_retries_before_success(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    provider = GeminiLLMProvider()
    attempts = []
    monkeypatch.setattr("virgo.providers.llm.gemini_provider.sleep", lambda _: None)

    def open_after_failures(*args, **kwargs):
        attempts.append(1)
        if len(attempts) < 3:
            raise HTTPError("https://example.test", 503, "unavailable", {}, None)
        return io.BytesIO(b'{"name":"models/test"}')

    monkeypatch.setattr("virgo.providers.llm.gemini_provider.urlopen", open_after_failures)
    assert provider.health_check()
    assert len(attempts) == 3


def test_newer_gemini_model_uses_supported_thinking_level():
    provider = GeminiLLMProvider()
    payload = provider._payload(LLMRequest(prompt="hello", model="gemini-3.8-flash"))
    assert payload["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


def test_self_build_model_order_prefers_38(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    provider = GeminiLLMProvider(model="gemini-3.8-flash", fallback_models=("gemini-3-flash-preview",))
    assert provider.list_models() == (
        "gemini-3.8-flash", "gemini-3-flash-preview"
    )


def test_quota_uses_second_model_before_any_output(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    provider = GeminiLLMProvider(model="first", fallback_models=("second",))
    attempts = []

    def stream_model(request, cancellation, actions):
        attempts.append(request.model)
        if request.model == "first":
            raise ProviderUnavailableError("Gemini quota reached; retry later.", source_module=__name__)
        yield LLMStreamChunk(text_delta="OK", done=False, model=request.model)
        yield LLMStreamChunk(text_delta="", done=True, model=request.model)

    monkeypatch.setattr(provider, "_stream_model", stream_model)
    result = provider.generate(LLMRequest(prompt="hello", model="first"))
    assert result.text == "OK" and result.model == "second"
    assert attempts == ["first", "second"]


def test_completed_tool_turn_records_reviewable_trace(monkeypatch, tmp_path):
    monkeypatch.setenv("VIRGO_TEACHER_DATA_DIR", str(tmp_path))
    provider = GeminiLLMProvider()
    pages = iter([
        b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"search_web","args":{"query":"moon"}}}]},"finishReason":"STOP"}]}\n\n',
        b'data: {"candidates":[{"content":{"parts":[{"text":"Moon result"}]},"finishReason":"STOP"}]}\n\n',
    ])
    monkeypatch.setattr(provider, "_open", lambda *args: io.BytesIO(next(pages)))
    monkeypatch.setattr("virgo.providers.llm.gemini_provider.execute_action", lambda *args: {"ok": True})
    list(provider.stream(LLMRequest(prompt="Find the moon", model=provider.model)))
    row = json.loads((tmp_path / "teacher_candidates.jsonl").read_text(encoding="utf-8"))
    assert row["review_status"] == "pending"
    assert row["steps"] == [{"tool": "search_web", "arguments": {"query": "moon"}, "result": {"ok": True}}]
