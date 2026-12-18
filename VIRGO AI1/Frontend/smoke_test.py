"""Configured model + real Qt conversation and database integration check."""

import os
import json
from time import monotonic
from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory
from launch import configure, ROOT

configure()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["VIRGO_REDUCED_MOTION"] = "1"
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from apps.desktop.controller import DesktopApplicationController
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.infrastructure.config import AppSettings
from virgo.providers.llm.virgo_slm_provider import VirgoSLMProvider
from virgo.contracts.models import LLMRequest

from virgo.providers.llm.gemini_provider import GeminiLLMProvider
from virgo.slm.native import NativeProvider, native_mode
native = NativeProvider(ROOT / "Database" / "models" / "virgo-native")
use_native = native_mode()
cloud = not use_native and bool(os.getenv("GEMINI_API_KEY", "").strip())
generation = "native_generation" if use_native else "gemini_generation" if cloud else "local_generation"
provider = native if use_native else GeminiLLMProvider() if cloud else VirgoSLMProvider(ROOT / "Database" / "models" / "virgo-slm")
model = provider.model if cloud else provider.model_name
result = {generation: False, "ui_chat": False, "voice_end": False,
          "floating_quick_chat": False, "sqlite_created": False,
          "live_api_error": None}
try:
    assert provider.health_check(), "Run Train-VIRGO.ps1 first." if use_native else "Provider unavailable."
    reply = provider.generate(
        LLMRequest(prompt="France ka capital kaunsa hai?" if use_native else "Say hello briefly.",
                   model=model, max_tokens=512)
    )
    assert reply.text.strip()
    if use_native:
        assert "Paris" in reply.text
        if native._verified(native._version()).get("revision", 1) >= 2:
            assert native._load()[2] is None
            general = provider.generate(LLMRequest(
                prompt="Explain what a queue does.", model=model, max_tokens=128,
            ))
            assert "first in" in general.text.casefold()
            result["neural_general"] = True
    result[generation] = True
except Exception as error:
    result["live_api_error"] = f"{type(error).__name__}: {str(error)[:180]}"
    (ROOT / "Backend/live-test-results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
    raise SystemExit(2)
print("Configured model generation passed", flush=True)
app = QApplication([])
test_directory = TemporaryDirectory(prefix="virgo-smoke-")
test_data = Path(test_directory.name)
if use_native:
    import shutil
    source = native._version()
    target = test_data / "models" / "virgo-native"
    shutil.copytree(source, target / "versions" / source.name)
    (target / "active.txt").write_text(source.name, encoding="ascii")
window = VirgoMainWindow(
    AppSettings(data_directory=test_data),
    controller_factory=partial(DesktopApplicationController, auto_voice=False),
)
window.show()
controller = window.controller
controller.start()
started = monotonic()
sent = False
online_selected = False


def poll():
    global sent, online_selected
    view = controller.screens.conversation
    if not online_selected and controller._configured_models:
        controller.screens.settings.pipeline.setCurrentText("Standard")
        online_selected = True
    if (
        not sent
        and view.send.isEnabled()
        and model in controller._configured_models
    ):
        assert controller.screens.settings.model.currentText() == model
        if model.startswith("gemini-"):
            assert view.model_label.text() == "Gemini"
        controller.save_selected_settings()
        view.floating_assistant.input.setPlainText(
            "France ki rajdhani bata dogi?" if use_native else "Who developed you?"
        )
        view.floating_assistant.submit()
        sent = True
    if sent and controller._active_correlation_id is None and view.send.isEnabled():
        text = view.transcript.toPlainText()
        if "Virgo:" in text and len(text.split("Virgo:")[-1].strip()) > 2:
            result["ui_chat"] = text.count("Virgo:") == 1 and all(
                bubble.text.strip() for bubble in view._message_bubbles
            )
            if use_native:
                result["ui_chat"] &= "Paris" in text and not controller._live_enabled
            result["floating_quick_chat"] = (
                bool(view.floating_assistant.preview.text())
                and view.floating_assistant.preview.text()
                != "Ready · Ask Virgo from anywhere"
            )
            controller._voice_mode_enabled = True
            view.end_voice.click()
            result["voice_end"] = (
                not controller._voice_mode_enabled
                and not controller.hands_free.running
                and not view.microphone.isChecked()
            )
            if use_native:
                view.text_input.setText("/train status")
                controller.send_text()
                result["workspace_status"] = (
                    not controller._training_active
                    and not view.text_input.text()
                    and controller._native_panel.summary.text() in view.transcript.toPlainText()
                )
            window.grab().save(str(ROOT / "Backend/live-ui-test.png"))
            app.quit()
    if monotonic() - started > 90:
        app.quit()


timer = QTimer()
timer.timeout.connect(poll)
timer.start(100)
app.exec()
controller.close()
window.close()
result["sqlite_created"] = (test_data / "sessions/virgo.sqlite3").exists()
(ROOT / "Backend/live-test-results.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result), flush=True)
assert all(result[key] for key in (
    generation, "ui_chat", "floating_quick_chat", "voice_end", "sqlite_created"
)) and result.get("workspace_status", True), "Live integration check failed"

