from unittest.mock import Mock
from virgo.capabilities.desktop import interactive as desktop
from virgo.capabilities.tools.desktop_actions import execute_action, DECLARATIONS


def test_shared_handler_routes_desktop(monkeypatch):
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(desktop, "perform", handler)
    assert execute_action("desktop_windows", {})["ok"]
    handler.assert_called_once_with("desktop_windows", {})


def test_desktop_tools_exposed():
    names = {item["name"] for item in DECLARATIONS}
    assert {"desktop_" + action for action in
            ("windows", "focus", "observe", "screenshot", "move", "click", "scroll", "type", "hotkey")} <= names


def test_invalid_target_returns_failure():
    assert not desktop.perform("desktop_type", {"text": "must not type"})["ok"]


def test_background_window_never_receives_input(monkeypatch):
    monkeypatch.setattr(desktop, "_window", lambda handle: object())
    monkeypatch.setattr(desktop, "_observe", lambda window: {"foreground": False})
    result = desktop.perform("desktop_type", {"window_id": 123, "text": "must not type"})
    assert not result["ok"]
    assert "foreground" in result["message"]


def test_virtual_screen_includes_negative_secondary_monitor(monkeypatch):
    import ctypes
    metrics = {76: -1920, 77: -200, 78: 3840, 79: 1280}
    monkeypatch.setattr(ctypes, "windll", Mock(user32=Mock(GetSystemMetrics=lambda key: metrics[key])), raising=False)
    assert desktop._virtual_screen() == (-1920, -200, 1920, 1080)


def test_scroll_effect_requires_observed_change():
    before = [("Item", "Text", (0, 0, 20, 20))]
    assert desktop._scroll_effect(before, before) == "unchanged"
    assert desktop._scroll_effect(before, [("Item", "Text", (0, 10, 20, 30))]) == "moved"
    assert desktop._scroll_effect([], []) == "unobservable"


def test_visual_scroll_ignores_caret_but_detects_content():
    from PIL import Image, ImageDraw
    before = Image.new("RGB", (100, 100), "white")
    caret = before.copy()
    ImageDraw.Draw(caret).rectangle((10, 10, 11, 25), fill="black")
    content = before.copy()
    ImageDraw.Draw(content).rectangle((10, 10, 80, 40), fill="black")
    assert not desktop._visual_scroll_changed(before, caret)
    assert desktop._visual_scroll_changed(before, content)
def test_voice_stream_reuses_bubble_and_keeps_status_out_of_text(app, tmp_path):
    from functools import partial
    from apps.desktop.controller import DesktopApplicationController
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    try:
        window.show()
        controller = window.controller
        view = controller.screens.conversation
        controller._voice_mode_enabled = True
        controller.live_voice.partial_transcript.emit("Virgo", "Live words")
        bubble = view._message_bubbles[-1]
        assert bubble.text == "Live words"
        assert "Live words" not in view.transcript.toPlainText()
        controller.live_voice.transcript.emit("Virgo", "Live words finished.", True)
        assert view._message_bubbles[-1] is bubble
        assert bubble.text == "Live words finished."
        controller.live_voice.partial_transcript.emit("User", "Ruko")
        controller.live_voice.transcript.emit("User", "Ruko", False)
        assert view._message_bubbles[-1].text == "Ruko"
        assert "[interrupted]" not in view.transcript.toPlainText()
        assert "Live words finished." in view.transcript.toPlainText()
    finally:
        window.close()
