from types import SimpleNamespace

from virgo.capabilities.browser.vision import describe
from virgo.capabilities.tools.desktop_actions import DECLARATIONS


def test_image_description_uses_configured_model_without_returning_image(monkeypatch):
    from google import genai
    from google.genai import types

    calls = []

    class Client:
        models = SimpleNamespace(generate_content=lambda **kwargs: calls.append(kwargs) or SimpleNamespace(text="Apply button at top right"))

        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "test-key"

        def close(self):
            pass

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-vision-model")
    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(types.Part, "from_bytes", lambda **kwargs: ("image", kwargs["mime_type"]))
    assert any(item["name"] == "browser_vision" for item in DECLARATIONS)
    result = describe(b"png-bytes", "Find Apply")
    assert result == {"ok": True, "description": "Apply button at top right"}
    assert calls[0]["model"] == "test-vision-model"
    assert "png-bytes" not in str(result)


def test_image_description_needs_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert not describe(b"png-bytes")["ok"]
