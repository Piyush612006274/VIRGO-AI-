"""Hands-free UI and microphone state regressions with no real recording."""

from collections import deque
from functools import partial
from types import SimpleNamespace

from PySide6.QtTest import QSignalSpy

from test_voice_endpointing import chunk

from apps.desktop.controller import DesktopApplicationController
from apps.desktop.hands_free import HandsFreeMicrophone
from apps.desktop.widgets.reference_orb import orb_mode
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.infrastructure.config import AppSettings


def test_orb_modes_follow_runtime_states():
    assert orb_mode("idle") == "normal"
    assert orb_mode("listening") == "listening"
    assert orb_mode("processing_speech") == "thinking"
    assert orb_mode("thinking") == "thinking"
    assert orb_mode("speaking") == "normal"


def test_original_orb_motion_assets_decode_for_playback(app):
    from apps.desktop.widgets.reference_orb import ReferenceOrbWidget

    orb = ReferenceOrbWidget()
    orb._start_loader()
    spy = QSignalSpy(orb._loader.loaded)
    errors = QSignalSpy(orb._loader.failed)
    try:
        assert orb._loader.wait(30000), "Timed out while decoding original orb loops"
        app.processEvents()
        assert errors.count() == 0, [errors.at(i) for i in range(errors.count())]
        loops = {spy.at(index)[0]: spy.at(index) for index in range(spy.count())}
        assert set(loops) == {"normal", "listening", "thinking"}
        for _mode, (_name, frames, fps) in loops.items():
            assert frames and fps > 0
            assert frames[0].width() == frames[0].height() == 320
    finally:
        orb._stop_loader()
        orb.close()


def test_dashboard_has_no_visible_cards_or_push_to_talk(app, tmp_path):
    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    window.show()
    app.processEvents()
    try:
        view = window.controller.screens.conversation
        assert view.core.isVisible() and not view.chat_scroll.isVisible()
        home_width = view.core.width()
        assert home_width in (104, 138)
        view.append_message("Virgo", "Test reply")
        assert view.chat_scroll.isVisible() and view.core.isVisible()
        assert view.core.parentWidget() is view.floating_assistant
        assert view.floating_assistant._mode == "workspace"
        assert view.core.width() == 84
        view.transcript.clear()
        assert view.core.isVisible() and not view.chat_scroll.isVisible()
        assert view.core.parentWidget() is view.home_orb_layout.parentWidget()
        assert not view.core.draggable and view.core.width() == home_width
        assert not view.push_to_talk.isVisible()
        assert not window.shell_view.content.navigation.isVisible()
        assert not window.shell_view.header.isVisible()
        assert not view.activity.isVisible()
    finally:
        window.close()


def test_speaker_gate_discards_echo_and_mute_closes_capture(app):
    captures = []

    class Capture:
        def __init__(self, config):
            self.chunks = deque()
            self.closed = False
            captures.append(self)

        def open(self):
            pass

        def start(self):
            pass

        def get_chunk(self):
            return self.chunks.popleft() if self.chunks else None

        def close(self):
            self.closed = True

    mic = HandsFreeMicrophone(Capture)
    mic.start(SimpleNamespace(device_id=0, default_sample_rate=16000))
    received = []
    mic.utterance.connect(received.append)
    mic.speech_started.connect(lambda: mic.suspend(False))
    capture = captures[-1]
    mic.suspend(True)
    capture.chunks.extend(
        [chunk(0.08) for _ in range(20)] + [chunk() for _ in range(25)]
    )
    mic._poll()
    assert not received
    mic.suspend(False)
    mic._resume_after = 0
    capture.chunks.extend(
        [chunk(0.08) for _ in range(20)] + [chunk() for _ in range(25)]
    )
    mic._poll()
    assert len(received) == 1
    mic.stop()
    assert capture.closed and not mic.running


def test_pending_voice_waits_for_interrupted_turn(app, tmp_path):
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    events = []
    controller.interrupt_response = lambda: events.append("interrupted")
    controller._active_correlation_id = "existing-turn"
    chunks = (chunk(0.07),)
    try:
        controller._receive_utterance(chunks)
        assert controller._pending_utterance == chunks
        assert events == ["interrupted"]
        assert not controller._recognizing
    finally:
        controller._active_correlation_id = None
        window.close()


def test_end_voice_stops_capture_and_replies(app, tmp_path):
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    view = controller.screens.conversation
    controller._voice_mode_enabled = True
    controller._pending_utterance = (chunk(0.07),)
    try:
        view.end_voice.click()
        assert not controller._voice_mode_enabled
        assert not view.microphone.isChecked()
        assert not controller.hands_free.running
        assert controller._speech_cancelled.is_set()
        assert controller._pending_utterance is None
        assert view.end_voice.text() == "Start voice"
        controller._receive_utterance((chunk(0.07),))
        assert not controller._recognizing
    finally:
        window.close()
