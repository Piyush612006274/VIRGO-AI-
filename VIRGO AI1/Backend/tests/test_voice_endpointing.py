"""Speech endpointing uses audio duration, and never transcribes silence."""

import numpy as np

from virgo.capabilities.voice.endpointing import SpeechSegmenter
from virgo.contracts.models import AudioChunk


def chunk(amplitude=0, sequence=0, duration=0.03):
    frames = round(16000 * duration)
    samples = (np.sin(np.arange(frames) * 0.12) * amplitude * 32767).astype("<i2")
    return AudioChunk(
        pcm_bytes=samples.tobytes(),
        sample_rate=16000,
        channels=1,
        sample_format="int16",
        frame_count=frames,
        sequence=sequence,
        captured_at_ns=sequence + 1,
    )


def test_silence_never_starts_speech_or_emits_utterances():
    segmenter = SpeechSegmenter()
    for i in range(3000):
        update = segmenter.feed(chunk(sequence=i))
        assert not update.started and not update.utterance
    assert not segmenter.speaking
    assert len(segmenter._preroll) <= 12


def test_speech_ends_after_pause_and_includes_preroll():
    segmenter = SpeechSegmenter()
    for i in range(8):
        segmenter.feed(chunk(sequence=i))
    updates = [segmenter.feed(chunk(0.07, i)) for i in range(8, 28)]
    assert sum(u.started for u in updates) == 1
    assert not any(u.utterance for u in updates)
    tail = [segmenter.feed(chunk(sequence=i)) for i in range(28, 53)]
    utterances = [u.utterance for u in tail if u.utterance]
    assert len(utterances) == 1
    assert utterances[0][0].sequence < 8
    assert not segmenter.speaking


def test_a_single_click_is_not_a_speech_turn():
    segmenter = SpeechSegmenter()
    updates = [segmenter.feed(chunk(0.7))]
    updates.extend(segmenter.feed(chunk()) for _ in range(30))
    assert not any(u.started or u.utterance for u in updates)


def test_quiet_short_confirmation_with_consonant_gap_is_one_turn():
    segmenter = SpeechSegmenter()
    amplitudes = [0] * 10 + [0.009, 0.009, 0, 0.009, 0.009, 0.009] + [0] * 25
    updates = [segmenter.feed(chunk(value, i)) for i, value in enumerate(amplitudes)]
    assert sum(u.started for u in updates) == 1
    utterances = [u.utterance for u in updates if u.utterance]
    assert len(utterances) == 1
    assert utterances[0][0].sequence <= 10


def test_dc_bias_is_not_speech():
    from dataclasses import replace

    segmenter = SpeechSegmenter()
    for i in range(100):
        block = chunk(sequence=i)
        pcm = np.full(block.frame_count, 1500, dtype="<i2").tobytes()
        update = segmenter.feed(replace(block, pcm_bytes=pcm))
        assert not update.started and not update.utterance


def test_continuous_speech_is_bounded():
    segmenter = SpeechSegmenter(maximum_seconds=1)
    outputs = [segmenter.feed(chunk(0.08, i)) for i in range(50)]
    utterances = [u.utterance for u in outputs if u.utterance]
    assert len(utterances) == 1
    assert sum(c.frame_count / c.sample_rate for c in utterances[0]) <= 1.04


def test_short_pause_inside_speech_does_not_split_turn():
    segmenter = SpeechSegmenter()
    for _ in range(10):
        segmenter.feed(chunk(0.08))
    for _ in range(10):
        assert not segmenter.feed(chunk()).utterance
    for _ in range(10):
        assert not segmenter.feed(chunk(0.08)).utterance
    assert segmenter.speaking


def test_reset_discards_incomplete_speech():
    segmenter = SpeechSegmenter()
    for _ in range(12):
        segmenter.feed(chunk(0.08))
    segmenter.reset()
    for _ in range(30):
        assert not segmenter.feed(chunk()).utterance
