"""Live Gemini + real Qt conversation and database integration check."""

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
from virgo.providers.llm.gemini_provider import GeminiLLMProvider
from virgo.contracts.models import LLMRequest

provider = GeminiLLMProvider()
result = {"gemini_live_generation": False, "ui_chat": False, "voice_end": False,
          "sqlite_created": False, "live_api_error": None}
try:
    assert provider.health_check()
    reply = provider.generate(
        LLMRequest(prompt="Reply with only: Virgo connected", model=provider.model)
    )
    assert reply.text.strip()
    result["gemini_live_generation"] = True
except Exception as error:
    result["live_api_error"] = f"{type(error).__name__}: {str(error)[:180]}"
    (ROOT / "Backend/live-test-results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
    raise SystemExit(2)
print("Live Gemini streaming generation passed", flush=True)
app = QApplication([])
test_directory = TemporaryDirectory(prefix="virgo-smoke-")
from pathlib import Path

test_data = Path(test_directory.name)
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
        controller.screens.settings.pipeline.setCurrentText("Gemini Live")
        online_selected = True
    if (
        not sent
        and view.send.isEnabled()
        and provider.model in controller._configured_models
    ):
        # Select Gemini explicitly, then send through the actual UI signal.
        controller.screens.settings.model.setCurrentText(provider.model)
        controller.save_selected_settings()
        view.text_input.setText("Hi Virgo, reply with one short Hinglish greeting.")
        view.send.click()
        sent = True
    if sent and controller._active_correlation_id is None and view.send.isEnabled():
        text = view.transcript.toPlainText()
        if "Virgo:" in text and len(text.split("Virgo:")[-1].strip()) > 2:
            result["ui_chat"] = True
            controller._voice_mode_enabled = True
            view.end_voice.click()
            result["voice_end"] = (
                not controller._voice_mode_enabled
                and not controller.hands_free.running
                and not view.microphone.isChecked()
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
assert all(result[key] for key in ("gemini_live_generation", "ui_chat", "voice_end", "sqlite_created")), "Live integration check failed"
