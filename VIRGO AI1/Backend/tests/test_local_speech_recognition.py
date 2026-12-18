"""No microphone or internet connection needed."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from virgo.capabilities.voice.speech_text import normalize_voice_turn
from virgo.contracts.models import STTTask, STTTranscriptionRequest
from virgo.providers.stt.faster_whisper_provider import (
    FasterWhisperSTTProvider,
    _convert_pcm_to_provider_audio,
    _short_clip_model,
)


def waveform(frequency=440, sample_rate=16_000, **kwargs):
    samples = np.sin(2 * np.pi * frequency * np.arange(sample_rate) / sample_rate)
    return STTTranscriptionRequest(
        pcm_bytes=(samples * 15000).astype("<i2").tobytes(),
        sample_rate=sample_rate,
        channels=1,
        **kwargs,
    )


def local_stt():
    model = Mock()
    model.transcribe.return_value = (
        [SimpleNamespace(text=" Virgo "), SimpleNamespace(text="kaisi ho?")],
        SimpleNamespace(language="hi", language_probability=0.85),
    )
    provider = FasterWhisperSTTProvider(backend=Mock(load_model=Mock(return_value=model)))
    provider.load()
    return provider, model


@pytest.mark.parametrize("sample_rate", [44_100, 48_000])
def test_downsampling_suppresses_aliases_and_preserves_speech(sample_rate):
    high = _convert_pcm_to_provider_audio(waveform(12_000, sample_rate))
    voice = _convert_pcm_to_provider_audio(waveform(440, sample_rate))
    assert high.shape == voice.shape == (16_000,)
    assert np.std(high[100:-100]) < 0.001
    assert np.std(voice) > 0.30


def test_silence_and_offset_skip_recognition():
    provider, model = local_stt()
    for value in (0, 900):
        result = provider.transcribe(STTTranscriptionRequest(
            pcm_bytes=np.full(48000, value, dtype="<i2").tobytes(),
            sample_rate=48000,
            channels=1,
        ))
        assert result.transcript == "" and result.duration_seconds == 1
        assert result.detected_language is None
    model.transcribe.assert_not_called()


def test_auto_detection_keeps_hindi_and_english_context(monkeypatch):
    monkeypatch.delenv("VIRGO_STT_LANGUAGE", raising=False)
    provider, model = local_stt()
    result = provider.transcribe(waveform())
    options = model.transcribe.call_args.kwargs
    assert options["language"] is None
    assert options["without_timestamps"] is True
    assert options["initial_prompt"] == "Virgo. Hinglish, Hindi, English."
    assert result.transcript == "Virgo kaisi ho?"
    assert result.language_confidence == 0.85


def test_language_override_and_request_precedence(monkeypatch):
    monkeypatch.setenv("VIRGO_STT_LANGUAGE", "hi")
    provider, model = local_stt()
    result = provider.transcribe(waveform())
    assert model.transcribe.call_args.kwargs["language"] == "hi"
    assert result.language_confidence is None
    provider.transcribe(waveform(language_hint="es", task=STTTask.TRANSLATE))
    options = model.transcribe.call_args.kwargs
    assert options["language"] == "es" and options["initial_prompt"] is None


def test_switch_language_without_reloading():
    provider, model = local_stt()
    for language in ("hi", "en", "auto"):
        provider.set_preferred_language(language)
        provider.transcribe(waveform())
        assert model.transcribe.call_args.kwargs["language"] == (
            None if language == "auto" else language
        )


@pytest.mark.parametrize(("heard", "normalized"), [
    ("Helo, Argo.", "Hello, Virgo."),
    ("Hello, Wago.", "Hello, Virgo."),
    ("Vargu, what is your condition?", "Virgo, what is your condition?"),
    ("Vargu, how are you?", "Virgo, how are you?"),
    ("Virgo, Kasi Ho.", "Virgo, kaisi ho."),
    ("वर्गु, कैसी हो?", "Virgo, कैसी हो?"),
    ("Mera Nam Kya He.", "Mera naam kya hai."),
    ("Mera Nam Kiyahi.", "Mera naam kya hai."),
])
def test_normalize_direct_voice_greetings(heard, normalized):
    assert normalize_voice_turn(heard) == normalized
    assert normalize_voice_turn(normalized) == normalized


@pytest.mark.parametrize("heard", [
    "What level?", "Argo", "Open Argo", "Read 'Hello, Argo.'",
    "Argo, open calculator", "Helo, Argo, delete that", "Virgo, haan",
    "Hello, Argonaut", "Helo, Argo.\nHow are you?", "Mera nam kya he file kholo",
])
def test_leave_ambiguous_or_action_turns_intact(heard):
    assert normalize_voice_turn(heard) == heard


def test_auto_language_and_decoder_share_only_an_identical_window_in_this_turn():
    class Model:
        calls = 0

        def encode(self, features):
            self.calls += 1
            return self.calls

        def detect_language(self, *, features):
            return self.encode(features)

        def transcribe(self, audio, **options):
            # faster-whisper omits the final mel column when generating segments.
            features = audio.reshape(1, -1)
            info = self.detect_language(features=features)

            def segments():
                yield self.encode(features[..., :-1].copy())
                yield self.encode(features[..., :-1] + 1)

            return segments(), info

    model = _short_clip_model(Model)()
    clip = np.arange(100, dtype=np.float32)
    for first in (1, 3):
        segments, info = model.transcribe(clip, language=None, without_timestamps=True)
        assert info == first
        assert list(segments) == [first, first + 1]
    # No retained features after the request, even for identical samples.
    assert model.encode(clip[:-1].reshape(1, -1)) == 5
    segments, info = model.transcribe(clip, language=None, without_timestamps=False)
    assert info == 6 and list(segments) == [7, 8]
