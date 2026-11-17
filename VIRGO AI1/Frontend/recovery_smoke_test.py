"""Force one Live disconnect and verify reconnection and retained context."""
import asyncio
import json
import os
import tempfile
import time

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from launch import configure, ROOT
configure()
from PySide6.QtCore import QCoreApplication
from virgo.providers.llm.live_voice import LiveVoice


def run():
    app = QCoreApplication.instance() or QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="virgo-recovery-test-") as directory:
        os.environ["VIRGO_DATA_DIRECTORY"] = directory
        voice = LiveVoice()
        states, errors, turns = [], [], []
        voice.status.connect(states.append)
        voice.error.connect(errors.append)
        voice.transcript.connect(lambda role, text, done: turns.append((role, text, done)))
        voice.start()
        voice.muted = True
        phase = 0
        deadline = time.monotonic() + 55
        try:
            while time.monotonic() < deadline and not errors:
                app.processEvents()
                replies = [text for role, text, done in turns if role == "Virgo" and done]
                if phase == 0 and voice.ready.is_set():
                    voice.submit_text("Remember the test phrase blue mango. Reply only Ready.")
                    phase = 1
                elif phase == 1 and replies:
                    asyncio.run_coroutine_threadsafe(
                        voice._session._ws.close(code=1011, reason="Controlled recovery test"),
                        voice._loop,
                    )
                    phase = 2
                elif phase == 2 and any(s.startswith("Reconnecting") for s in states) and voice.ready.is_set():
                    turns.clear()
                    voice.submit_text("What was the test phrase? Reply with only the phrase in English.")
                    phase = 3
                elif phase == 3 and replies:
                    break
                time.sleep(0.02)
        finally:
            voice.stop()
            voice.thread.join(3)
            app.processEvents()
        replies = [text for role, text, done in turns if role == "Virgo" and done]
        result = {"forced_disconnect": phase >= 2,
                  "reconnected": any(s.startswith("Reconnecting") for s in states),
                  "context_retained": phase == 3 and "blue mango" in " ".join(replies).lower(),
                  "errors": errors, "stopped": not voice.thread.is_alive()}
        (ROOT / "Backend/live-recovery-results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)
        assert result["reconnected"] and result["context_retained"] and not errors and result["stopped"]


if __name__ == "__main__":
    run()
