from virgo.capabilities.browser.vision import describe
from virgo.capabilities.tools.desktop_actions import DECLARATIONS


def test_browser_vision_reports_missing_local_model():
    assert any(item["name"] == "browser_vision" for item in DECLARATIONS)
    result = describe(b"png-bytes", "Find Apply")
    assert result == {"ok": False, "message": "Local screenshot understanding is not configured."}
