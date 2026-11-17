"""Check Windows Stereo Mix for actual speaker-device samples."""
import json
import time

import numpy as np
import sounddevice as sd


def main():
    rate = 48000
    duration = 1.5
    frames = int(rate * duration)
    t = np.arange(frames, dtype=np.float32) / rate
    signal = (0.09 * np.sin(2 * np.pi * 613 * t) +
              0.06 * np.sin(2 * np.pi * 997 * t)).astype(np.float32)
    captured = []
    def record(indata, frames, time_info, status):
        captured.append(indata[:, 0].copy())
    with sd.InputStream(device=14, samplerate=rate, channels=1, dtype="float32", callback=record):
        time.sleep(0.3)
        sd.play(signal, samplerate=rate, device=8, blocking=True)
        time.sleep(0.5)
    sample = np.concatenate(captured)
    size = 1 << (len(sample) + len(signal) - 1).bit_length()
    correlation = np.fft.irfft(np.fft.rfft(sample, size) *
                               np.conj(np.fft.rfft(signal, size)), size)
    denominator = float(np.linalg.norm(signal) * np.linalg.norm(sample))
    peak = float(np.max(np.abs(correlation[:int(rate * 0.8)]))) / denominator if denominator else 0
    result = {"stereo_mix_device": 14, "speaker_device": 8,
              "captured_seconds": round(len(sample) / rate, 2),
              "captured_rms": round(float(np.sqrt(np.mean(sample ** 2))), 6),
              "loopback_correlation": round(peak, 4), "output_detected": peak > 0.1}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
