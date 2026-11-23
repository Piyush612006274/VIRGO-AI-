from unittest.mock import Mock

from virgo.capabilities.tools.desktop_actions import execute_action
from virgo.providers.llm.live_voice import AudioBuffer


def test_audio_buffer_preserves_partial_frames():
    buffer = AudioBuffer()
    buffer.put(b"12345")
    assert buffer.read(3) == b"123"
    assert buffer.read(3) == b"45\0"
    buffer.put(b"old")
    buffer.clear()
    assert buffer.read(3) == b"\0\0\0"


def test_audio_buffer_marks_playback_active_until_echo_tail_passes(monkeypatch):
    import virgo.providers.llm.live_voice as live_voice

    clock = [10.0]
    monkeypatch.setattr(live_voice, "monotonic", lambda: clock[0])
    buffer = AudioBuffer()
    assert not buffer.playback_active()
    buffer.put(b"\x01\x00")
    assert buffer.playback_active()
    assert buffer.read(2) == b"\x01\x00"
    assert buffer.playback_active()
    clock[0] += 0.41
    assert not buffer.playback_active()


def test_audio_backlog_keeps_recent_audio_without_killing_live_session():
    buffer = AudioBuffer()
    buffer.put(b"a" * buffer.MAX_BYTES)
    buffer.put(b"b" * 4000)
    assert len(buffer.data) == buffer.MAX_BYTES
    assert buffer.data[-4000:] == b"b" * 4000
    assert buffer.generation == 1
    buffer.put(b"c" * (buffer.MAX_BYTES + 200))
    assert len(buffer.data) == buffer.MAX_BYTES
    assert buffer.data[-200:] == b"c" * 200


def test_system_action_launch_uses_fixed_executable(monkeypatch):
    monkeypatch.setattr(
        "virgo.capabilities.tools.installed_apps._registry_apps", lambda: iter([])
    )
    monkeypatch.setattr(
        "virgo.capabilities.tools.installed_apps._shortcuts", lambda: iter([])
    )
    monkeypatch.setattr("shutil.which", lambda name: "C:/Windows/notepad.exe")
    launch = Mock(return_value=Mock(pid=123))
    monkeypatch.setattr("subprocess.Popen", launch)
    result = execute_action("open_app", {"app": "notepad"})
    assert result["ok"] and result["pid"] == 123
    launch.assert_called_once_with(["C:/Windows/notepad.exe"], shell=False)
    assert not execute_action("open_app", {"app": "notepad.exe & del *"})["ok"]


def test_rejects_unsafe_urls_and_unknown_actions():
    assert not execute_action("open_website", {"url": "file:///C:/Windows"})["ok"]
    assert not execute_action("run_shell", {"command": "anything"})["ok"]
    assert execute_action("system_status", {})["ok"]


def test_live_controls_do_not_start_local_recognition(app, tmp_path, monkeypatch):
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    controller = window.controller
    controller.repository.initialize()
    controller.knowledge_repository.initialize()
    monkeypatch.setattr(controller.live_voice, "start", Mock(return_value=True))
    monkeypatch.setattr(controller.live_voice, "stop", Mock())
    try:
        controller._live_enabled = True
        controller._ensure_active_session()
        existing_session = controller._active_session_id
        controller._begin_voice_conversation()
        assert controller._active_session_id == existing_session
        assert len(controller.repository.list_sessions()) == 1
        assert controller._voice_mode_enabled
        assert not controller.hands_free.running
        controller._toggle_microphone(False)
        assert controller.live_voice.muted
        controller._toggle_voice_session()
        assert not controller._voice_mode_enabled
        controller.live_voice.stop.assert_called()
    finally:
        window.close()
