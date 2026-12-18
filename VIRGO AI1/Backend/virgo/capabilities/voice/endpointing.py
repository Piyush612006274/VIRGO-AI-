"""Bounded local speech endpointing; silence never invokes recognition."""

from collections import deque
from dataclasses import dataclass

import numpy as np

from virgo.contracts.models import AudioChunk


@dataclass(frozen=True)
class SpeechUpdate:
    level: float
    started: bool = False
    utterance: tuple[AudioChunk, ...] = ()


class SpeechSegmenter:
    def __init__(
        self, *, silence_seconds=0.65, minimum_voiced=0.12, maximum_seconds=18
    ):
        self.silence_seconds = silence_seconds
        self.minimum_voiced = minimum_voiced
        self.maximum_seconds = maximum_seconds
        self.noise = 0.0015
        self.reset()

    def reset(self):
        self._preroll = deque(maxlen=12)
        self._chunks = []
        self._candidate = 0.0
        self._gap = 0.0
        self._voiced = 0.0
        self._silence = 0.0
        self._duration = 0.0
        self.speaking = False

    def feed(self, chunk: AudioChunk) -> SpeechUpdate:
        if chunk.sample_format != "int16":
            raise ValueError("Hands-free endpointing requires int16 PCM")
        samples = np.frombuffer(chunk.pcm_bytes, dtype="<i2").astype(np.float32) / 32768
        # A microphone's DC bias is not speech. Measure AC energy per channel.
        samples = samples.reshape(-1, chunk.channels)
        rms = float(np.sqrt(np.mean(np.var(samples, axis=0))))
        duration = chunk.frame_count / chunk.sample_rate
        # Use a lower release threshold for soft trailing syllables. A brief
        # gap between consonants should not discard a short "haan" or "yes".
        if self.speaking:
            threshold = max(0.003, min(0.035, self.noise * 2))
        else:
            threshold = max(0.004, min(0.045, self.noise * 3))
        voiced = rms >= threshold
        level = min(1.0, rms * 12)
        started = False
        if not self.speaking:
            self._preroll.append(chunk)
            if not voiced:
                self.noise = 0.98 * self.noise + 0.02 * min(rms, threshold)
                self._gap += duration
                if self._gap > 0.04:
                    self._candidate = 0
                return SpeechUpdate(level)
            self._gap = 0.0
            self._candidate += duration
            if self._candidate < min(0.12, self.minimum_voiced):
                return SpeechUpdate(level)
            self.speaking = True
            started = True
            self._chunks = list(self._preroll)
            self._duration = sum(c.frame_count / c.sample_rate for c in self._chunks)
            self._voiced = self._candidate
        else:
            self._chunks.append(chunk)
            self._duration += duration
            if voiced:
                self._voiced += duration
        self._silence = 0 if voiced else self._silence + duration
        if (
            self._silence >= self.silence_seconds
            or self._duration >= self.maximum_seconds
        ):
            utterance = (
                tuple(self._chunks) if self._voiced >= self.minimum_voiced else ()
            )
            self.reset()
            return SpeechUpdate(level, started, utterance)
        return SpeechUpdate(level, started)
