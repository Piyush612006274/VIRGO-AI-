from functools import partial
from unittest.mock import Mock

from apps.desktop.controller import DesktopApplicationController
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.infrastructure.config import AppSettings
from pathlib import Path


def test_gemini_live_default_and_mode_switch(app, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    monkeypatch.setattr(controller, "_run", Mock())
    monkeypatch.setattr(controller.live_voice, "stop", Mock())
    try:
        assert controller._live_enabled
        assert controller.screens.settings.pipeline.currentText() == "Gemini Live"
        controller.screens.settings.pipeline.setCurrentText("Standard")
        assert not controller._live_enabled
        controller.screens.settings.pipeline.setCurrentText("Gemini Live")
        assert controller._live_enabled
    finally:
        window.close()


def test_desktop_defaults_to_gemini_even_when_local_slm_is_installed(app, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    models_root = Path(__file__).resolve().parents[2] / "Database"
    if not (models_root / "models" / "virgo-slm" / "manifest.json").is_file():
        return
    window = VirgoMainWindow(
        AppSettings(data_directory=models_root),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    try:
        assert "virgo-slm-smollm2-135m" not in window.controller.llm.list_models()
        assert all(model.startswith("gemini-") for model in window.controller.llm.list_models())
    finally:
        window.close()
