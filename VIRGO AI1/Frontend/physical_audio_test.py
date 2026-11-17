"""Bounded acoustic loop test; never stores microphone samples."""
from __future__ import annotations

import json
import threading
import time
from time import perf_counter

import numpy as np
import sounddevice as sd
from launch import configure

configure()

from virgo.capabilities.voice import AudioPlaybackService, MicrophoneCaptureService
from virgo.contracts.models import MicrophoneCaptureConfiguration, TTSAudioResult


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=int)
    parser.add_argument("--output", type=int)
    args = parser.parse_args()
    default_input, default_output = sd.default.device
    input_id = default_input if args.input is None else args.input
    output_id = default_output if args.output is None else args.output
    rate = 48000
    duration = 1.5
    frames = int(rate * duration)
    t = np.arange(frames, dtype=np.float32) / rate
    # Quiet, band-limited signal; baseline has no playback.
    signal = (0.07 * np.sin(2 * np.pi * 613 * t) +
              0.05 * np.sin(2 * np.pi * 997 * t)).astype(np.float32)
    started = perf_counter()
    baseline = sd.rec(frames, samplerate=rate, channels=1, device=input_id, dtype="float32")
    sd.wait()
    baseline_rms = float(np.sqrt(np.mean(baseline ** 2)))
    recorded = sd.playrec(signal.reshape(-1, 1), samplerate=rate, channels=1,
                          device=(input_id, output_id), dtype="float32")
    sd.wait()
    capture_rms = float(np.sqrt(np.mean(recorded ** 2)))
    # Sample-accurate cross-correlation avoids missing the tone's phase.
    sample = recorded[:, 0]
    fft_size = 1 << (2 * frames - 1).bit_length()
    correlation = np.fft.irfft(
        np.fft.rfft(sample, fft_size) * np.conj(np.fft.rfft(signal, fft_size)), fft_size
    )
    first, last = int(rate * 0.01), int(rate * 0.30)
    denominator = float(np.linalg.norm(signal) * np.linalg.norm(sample))
    peak = float(np.max(np.abs(correlation[first:last]))) / denominator if denominator else 0.0
    # Reopen both devices after release to verify reconnect ability.
    with sd.InputStream(device=input_id, samplerate=rate, channels=1), sd.OutputStream(
        device=output_id, samplerate=rate, channels=1
    ):
        pass
    capture = MicrophoneCaptureService(MicrophoneCaptureConfiguration(
        device_id=int(input_id), sample_rate=rate, channels=1, block_size=480,
        maximum_buffered_chunks=64,
    ))
    capture.open()
    capture.start()
    time.sleep(0.2)
    captured_chunk = capture.get_chunk()
    capture.cancel()
    cancelled = capture.is_cancelled
    capture.close()
    capture.open()
    capture.start()
    time.sleep(0.1)
    capture.stop()
    capture.close()
    playback = AudioPlaybackService()
    tone = (signal[:int(rate * 0.5)] * 32767).astype("<i2")
    long_audio = TTSAudioResult(
        pcm_bytes=np.tile(tone, 8).tobytes(), sample_rate=rate, channels=1,
        sample_format="int16", frame_count=len(tone) * 8,
        provider_name="hardware-test", voice="test-tone",
    )
    errors = []
    thread = threading.Thread(target=lambda: _play(playback, long_audio, output_id, errors))
    thread.start()
    deadline = perf_counter() + 3
    while not playback.is_playing and perf_counter() < deadline:
        time.sleep(0.01)
    was_playing = playback.is_playing
    if was_playing:
        playback.stop()
    thread.join(timeout=5)
    interrupted = was_playing and not playback.is_playing and not thread.is_alive() and not errors
    result = {"input_device_id": int(input_id), "output_device_id": int(output_id),
              "baseline_rms": round(baseline_rms, 6), "playback_capture_rms": round(capture_rms, 6),
              "peak_acoustic_correlation": round(peak, 4),
              "acoustic_signal_detected": peak > 0.08,
              "reconnect_passed": True, "capture_chunk_received": captured_chunk is not None,
              "capture_cancelled": cancelled, "playback_interrupted": interrupted,
              "elapsed_seconds": round(perf_counter() - started, 3)}
    print(json.dumps(result))
    assert captured_chunk is not None and cancelled and interrupted


def _play(playback, audio, output_id, errors):
    try:
        playback.play(audio, device_id=int(output_id))
    except Exception as error:
        errors.append(type(error).__name__)


if __name__ == "__main__":
    main()
