"""Verify the actual mic remains gated while the physical speaker plays."""
import json
import os
import time
from types import SimpleNamespace

import numpy as np
import sounddevice as sd

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from launch import configure

configure()

from PySide6.QtWidgets import QApplication
from apps.desktop.hands_free import HandsFreeMicrophone
from virgo.capabilities.voice import MicrophoneCaptureService


def main():
    app = QApplication([])
    input_id, output_id = map(int, sd.default.device)
    microphone = HandsFreeMicrophone(MicrophoneCaptureService)
    utterances = []
    microphone.utterance.connect(utterances.append)
    microphone.start(SimpleNamespace(device_id=input_id, default_sample_rate=48000))
    t = np.arange(72000, dtype=np.float32) / 48000
    signal = (0.07 * np.sin(2 * np.pi * 613 * t)).astype(np.float32)
    try:
        microphone.suspend(True)
        sd.play(signal, samplerate=48000, device=output_id, blocking=True)
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        blocked = not utterances and microphone.running
        microphone.suspend(False)
    finally:
        microphone.stop()
    result = {"input_device_id": input_id, "output_device_id": output_id,
              "no_echo_turn_while_gated": blocked}
    print(json.dumps(result))
    assert blocked


if __name__ == "__main__":
    main()
