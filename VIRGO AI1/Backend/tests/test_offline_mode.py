from functools import partial
from unittest.mock import Mock

from apps.desktop.controller import DesktopApplicationController
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.infrastructure.config import AppSettings
from pathlib import Path


def test_gemini_live_default_and_mode_switch(app, tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_LLM_MODE", "legacy")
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


def test_desktop_offers_both_gemini_and_local_slm(app, monkeypatch, tmp_path):
    monkeypatch.setenv("VIRGO_LLM_MODE", "legacy")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    models_root = Path(__file__).resolve().parents[2] / "Database"
    if not (models_root / "models" / "virgo-slm" / "manifest.json").is_file():
        return
    from virgo.slm.provider import VirgoSLMProvider
    from virgo.contracts.models import AudioDeviceInventory
    local = VirgoSLMProvider(models_root / "models" / "virgo-slm")
    monkeypatch.setattr("apps.desktop.controller.VirgoSLMProvider", lambda path: local)
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    try:
        models = window.controller.llm.list_models()
        assert models[0].startswith("gemini-")
        assert "virgo-slm-smollm2-135m" in models
        controller = window.controller
        controller.repository.initialize()
        controller._inventory = AudioDeviceInventory()
        controller._configured_models = models
        monkeypatch.setattr(controller, "_run", Mock())
        combo = controller.screens.settings.model
        combo.addItems(models)
        combo.setCurrentText(local.model_name)
        assert controller.repository.load_settings().local_llm_model == local.model_name
        assert not controller._live_enabled
        controller.screens.settings.pipeline.setCurrentText("Gemini Live")
        assert controller._live_enabled
        assert combo.currentText().startswith("gemini-")
    finally:
        window.close()


def test_missing_native_checkpoint_does_not_enable_other_models(app, tmp_path, monkeypatch):
    monkeypatch.delenv("VIRGO_LLM_MODE", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    try:
        controller = window.controller
        assert controller._native is not None
        assert controller.llm.list_models() == ()
        controller.screens.settings.pipeline.setCurrentText("Gemini Live")
        assert controller.screens.settings.pipeline.currentText() == "Standard"
        assert not controller._live_enabled
        assert controller.screens.learning.train_conversation_slm.isEnabled()
    finally:
        window.close()
