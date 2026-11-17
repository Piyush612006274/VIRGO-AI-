"""Verify mute/reconnect against the installed microphone hardware."""
import json
import os
import time
from types import SimpleNamespace

import sounddevice as sd

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from launch import configure

configure()

from PySide6.QtWidgets import QApplication
from apps.desktop.hands_free import HandsFreeMicrophone
from virgo.capabilities.voice import MicrophoneCaptureService


def main():
    app = QApplication([])
    device = SimpleNamespace(device_id=int(sd.default.device[0]), default_sample_rate=48000)
    microphone = HandsFreeMicrophone(MicrophoneCaptureService)
    utterances = []
    microphone.utterance.connect(utterances.append)

    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    try:
        microphone.start(device)
        pump(0.4)
        microphone.suspend(True)
        before = len(utterances)
        pump(0.6)
        mute_blocked = len(utterances) == before
        microphone.stop()
        muted_closed = not microphone.running
        microphone.start(device)
        pump(0.4)
        reconnected = microphone.running
    finally:
        microphone.stop()
    result = {"device_id": device.device_id, "mute_blocked_utterances": mute_blocked,
              "mute_closed_capture": muted_closed, "reconnected": reconnected}
    print(json.dumps(result))
    assert all((mute_blocked, muted_closed, reconnected))


if __name__ == "__main__":
    main()
