"""Qt readiness regressions with injected offline providers; no models loaded."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("VIRGO_REDUCED_MOTION", "1")

import pytest
from PySide6.QtWidgets import QApplication

from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.contracts.errors import ProviderUnavailableError
from virgo.infrastructure.config import AppSettings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_missing_providers_are_independent(app, tmp_path):
    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    controller = window.controller
    # This case exercises the optional local STT/TTS pipeline.
    controller._live_enabled = False

    def fail():
        raise ProviderUnavailableError(
            "Injected offline provider", source_module=__name__
        )

    controller.discovery.discover = fail
    controller.llm.provider.list_models = fail
    controller._offline_providers = (controller.llm.provider,)
    controller.tts.load = fail
    controller.stt.load = fail
    try:
        data = controller._load_readiness()
        assert data["models"] == ()
        assert data["voices"] == ()
        assert not data["stt_ready"]
        assert len(data["errors"]) == 4
    finally:
        window.close()


def test_busy_reset_does_not_enable_missing_capabilities(app, tmp_path):
    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    try:
        view = window.controller.screens.conversation
        view.set_busy(True)
        view.set_busy(False)
        assert not view.send.isEnabled()
        assert not view.push_to_talk.isEnabled()
        assert not view.voice_mode.isEnabled()
    finally:
        window.close()
