from unittest.mock import Mock
import numpy as np
import pytest
import sounddevice as sd
from contextlib import ExitStack
from virgo.providers.llm.live_audio import PlaybackAdapter, _open
from virgo.providers.llm.live_voice import AudioBuffer


def test_native_48khz_microphone_is_negotiated(monkeypatch):
    monkeypatch.setattr(
        sd,
        "query_devices",
        lambda *a: {
            "name": "Mic",
            "default_samplerate": 48000,
            "max_input_channels": 2,
        },
    )

    def check(**kwargs):
        if kwargs["samplerate"] != 48000:
            raise sd.PortAudioError("Invalid sample rate")

    monkeypatch.setattr(sd, "check_input_settings", check)
    stream = Mock()
    stream.__enter__ = Mock(return_value=stream)
    stream.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(sd, "RawInputStream", Mock(return_value=stream))
    with ExitStack() as stack:
        result = _open(stack, "input", 9, lambda *a: Mock())
        assert result["device"] == 9 and result["rate"] == 48000


def test_playback_resamples_and_clears_cached_audio():
    buffer = AudioBuffer()
    buffer.put(np.full(2000, 1000, dtype="<i2").tobytes())
    playback = PlaybackAdapter(buffer, 48000, 2)
    out = bytearray(480 * 2 * 2)
    playback(out, 480, None, None)
    assert len(out) == 1920
    assert np.all(np.frombuffer(out, dtype="<i2") == 1000)
    buffer.clear()
    playback(out, 480, None, None)
    assert not any(out)


def test_live_playback_adapter_mutes_speaker_without_pausing_audio_buffer():
    buffer = AudioBuffer()
    buffer.put(np.full(2000, 1200, dtype="<i2").tobytes())
    muted = [True]
    playback = PlaybackAdapter(buffer, 24000, 1, is_muted=lambda: muted[0])
    out = bytearray(480 * 2)

    playback(out, 480, None, None)
    assert not any(out)

    muted[0] = False
    playback(out, 480, None, None)
    assert np.any(np.frombuffer(out, dtype="<i2") == 1200)


@pytest.mark.parametrize("rate", [16000, 24000, 44100, 48000])
def test_playback_arbitrary_callback_sizes(rate):
    buffer = AudioBuffer()
    playback = PlaybackAdapter(buffer, rate, 1)
    for frames in (1, 127, 882, 960, 100):
        out = bytearray(frames * 2)
        playback(out, frames, None, None)
        assert len(out) == frames * 2 and not any(out)


def test_voice_failure_resets_visible_controls(app, tmp_path):
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    try:
        controller = window.controller
        controller._voice_mode_enabled = True
        controller._live_status("Voice off")
        view = controller.screens.conversation
        assert not controller._voice_mode_enabled
        assert view.end_voice.text() == "Start voice"
        assert not view.microphone.isChecked()
        assert view.send.isEnabled()
    finally:
        window.close()


def test_session_refresh_does_not_reload_or_reset_chat(app, tmp_path):
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    c = window.controller
    c.repository.initialize()
    c.knowledge_repository.initialize()
    window.show()
    try:
        c.create_session()
        view = c.screens.conversation
        for i in range(70):
            view.append_message("User", "Message " + str(i))
        app.processEvents()
        before = view.transcript.toPlainText()
        scroll = view.chat_scroll.verticalScrollBar()
        scroll.setValue(scroll.maximum())
        c.refresh_sessions()
        app.processEvents()
        assert view.transcript.toPlainText() == before
        assert scroll.value() == scroll.maximum()
        view.append_message("Virgo", "Latest answer")
        app.processEvents()
        assert scroll.value() == scroll.maximum()
        scroll.setValue(scroll.maximum() // 3)
        position = scroll.value()
        view.append_message("Virgo", "New message while reading history")
        app.processEvents()
        assert scroll.value() == position
    finally:
        window.close()
