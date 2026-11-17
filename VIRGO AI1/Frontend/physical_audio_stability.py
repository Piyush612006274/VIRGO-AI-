"""Keep the real microphone open for 30 seconds without saving audio."""
import json
import time
from time import perf_counter

import sounddevice as sd
from launch import configure

configure()

from virgo.capabilities.voice import MicrophoneCaptureService
from virgo.contracts.models import MicrophoneCaptureConfiguration


def main():
    device = int(sd.default.device[0])
    capture = MicrophoneCaptureService(MicrophoneCaptureConfiguration(
        device_id=device, sample_rate=48000, channels=1, block_size=480,
        maximum_buffered_chunks=128,
    ))
    count = 0
    started = perf_counter()
    try:
        capture.open()
        capture.start()
        while perf_counter() - started < 30:
            if capture.get_chunk(timeout=0.1) is not None:
                count += 1
        capture.stop()
        dropped = capture.dropped_chunk_count
    finally:
        capture.close()
    result = {"device_id": device, "duration_seconds": round(perf_counter() - started, 2),
              "chunks": count, "dropped_chunks": dropped, "closed": True}
    print(json.dumps(result))
    assert count > 2500 and dropped == 0


if __name__ == "__main__":
    main()
