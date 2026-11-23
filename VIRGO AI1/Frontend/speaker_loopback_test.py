"""Check Windows Stereo Mix for actual speaker-device samples."""
import json
import time
from contextlib import ExitStack

import numpy as np
import sounddevice as sd


def main():
    devices = sd.query_devices()
    capture_device = next(
        (i for i, item in enumerate(devices)
         if "Stereo Mix" in item["name"] and item["max_input_channels"] > 0),
        None,
    )
    speaker_device = next(
        (i for i, item in enumerate(devices)
         if "Speakers (2- Realtek" in item["name"]
         and item["max_output_channels"] > 0
         and sd.query_hostapis(item["hostapi"])["name"] == "Windows WASAPI"),
        None,
    )
    if capture_device is None or speaker_device is None:
        print(json.dumps({"output_detected": False, "reason": "Realtek Stereo Mix or speaker unavailable"}))
        return
    rate = 48000
    duration = 1.5
    frames = int(rate * duration)
    t = np.arange(frames, dtype=np.float32) / rate
    signal = (0.09 * np.sin(2 * np.pi * 613 * t) +
              0.06 * np.sin(2 * np.pi * 997 * t)).astype(np.float32)
    captured = []
    microphone_captured = []
    microphone_device = next(
        (i for i, item in enumerate(devices)
         if "Microphone Array" in item["name"]
         and item["max_input_channels"] > 0
         and sd.query_hostapis(item["hostapi"])["name"] == "Windows WASAPI"),
        None,
    )
    def record(indata, frames, time_info, status):
        captured.append(indata[:, 0].copy())
    def record_microphone(indata, frames, time_info, status):
        microphone_captured.append(indata[:, 0].copy())
    with ExitStack() as stack:
        stack.enter_context(sd.InputStream(device=capture_device, samplerate=rate, channels=1, dtype="float32", callback=record))
        if microphone_device is not None:
            stack.enter_context(sd.InputStream(device=microphone_device, samplerate=rate, channels=1, dtype="float32", callback=record_microphone))
        time.sleep(0.3)
        sd.play(signal, samplerate=rate, device=speaker_device, blocking=True)
        time.sleep(0.5)
    def score(chunks):
        if not chunks:
            return 0.0, 0.0, 0.0
        sample = np.concatenate(chunks)
        size = 1 << (len(sample) + len(signal) - 1).bit_length()
        correlation = np.fft.irfft(np.fft.rfft(sample, size) *
                                   np.conj(np.fft.rfft(signal, size)), size)
        denominator = float(np.linalg.norm(signal) * np.linalg.norm(sample))
        peak = float(np.max(np.abs(correlation[:int(rate * 0.8)]))) / denominator if denominator else 0
        return len(sample) / rate, float(np.sqrt(np.mean(sample ** 2))), peak
    duration, rms, peak = score(captured)
    _, microphone_rms, microphone_peak = score(microphone_captured)
    result = {"stereo_mix_device": capture_device, "speaker_device": speaker_device,
              "captured_seconds": round(duration, 2),
              "captured_rms": round(rms, 6),
              "loopback_correlation": round(peak, 4), "output_detected": peak > 0.1,
              "microphone_device": microphone_device,
              "microphone_rms": round(microphone_rms, 6),
              "microphone_correlation": round(microphone_peak, 4),
              "microphone_detected": microphone_peak > 0.1}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
