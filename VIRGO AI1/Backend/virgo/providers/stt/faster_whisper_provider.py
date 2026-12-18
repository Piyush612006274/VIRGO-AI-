"""Explicit CPU-local faster-whisper transcription provider."""

from __future__ import annotations

import os
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

import numpy as np
import numpy.typing as npt

from virgo.contracts.errors import (
    ModelUnavailableError,
    ProviderUnavailableError,
    ValidationError,
)
from virgo.contracts.models import (
    STTTranscriptionRequest,
    STTTranscriptionResult,
)

PROVIDER_NAME = "faster-whisper"
PROVIDER_SAMPLE_RATE = 16_000
_SPELLING_HINTS = {
    None: "Virgo. Hinglish, Hindi, English.",
    "hi": "Virgo. हिंदी, Hinglish.",
    "en": "Virgo.",
}


def _preferred_language() -> str | None:
    """Skip language detection only when the user requests Hindi or English."""
    value = os.getenv("VIRGO_STT_LANGUAGE", "auto").strip().lower()
    return value if value in {"hi", "en"} else None


@dataclass(frozen=True, slots=True, kw_only=True)
class FasterWhisperProviderConfiguration:
    """Minimal explicit CPU-local model configuration."""

    model_name: str = "tiny"
    cache_directory: Path | None = None
    local_files_only: bool = True
    cpu_threads: int = 0
    beam_size: int = 5
    temperature: float = 0.0
    condition_on_previous_text: bool = False
    preferred_language: str | None = field(default_factory=_preferred_language)

    def __post_init__(self) -> None:
        if not self.model_name.strip():
            raise ValueError("model_name must not be empty")
        if not isinstance(self.cpu_threads, int) or self.cpu_threads < 0:
            raise ValueError("cpu_threads must be non-negative")
        if not isinstance(self.beam_size, int) or not 1 <= self.beam_size <= 10:
            raise ValueError("beam_size must be between one and ten")
        if (
            not isinstance(self.temperature, int | float)
            or isinstance(self.temperature, bool)
            or not 0.0 <= self.temperature <= 1.0
        ):
            raise ValueError("temperature must be between zero and one")
        if not isinstance(self.condition_on_previous_text, bool):
            raise ValueError("condition_on_previous_text must be a bool")
        if self.preferred_language not in (None, "hi", "en"):
            raise ValueError("preferred_language must be hi, en or None")


class _SegmentProtocol(Protocol):
    text: str


class _TranscriptionInfoProtocol(Protocol):
    language: str
    language_probability: float


class _WhisperModelProtocol(Protocol):
    def transcribe(
        self,
        audio: npt.NDArray[np.float32],
        *,
        language: str | None,
        task: str,
        vad_filter: bool,
        beam_size: int,
        temperature: float,
        condition_on_previous_text: bool,
        without_timestamps: bool,
        initial_prompt: str | None,
    ) -> tuple[Iterable[_SegmentProtocol], _TranscriptionInfoProtocol]: ...


class FasterWhisperBackendProtocol(Protocol):
    """Narrow injectable model-construction boundary."""

    def load_model(
        self,
        configuration: FasterWhisperProviderConfiguration,
    ) -> _WhisperModelProtocol: ...


class _FasterWhisperModuleProtocol(Protocol):
    def WhisperModel(self, model_size_or_path: str, **kwargs: object) -> object: ...


def _short_clip_model(model_class):
    """Share the first encoder result between language detection and decoding.

    faster-whisper 1.2 encodes short auto-detected utterances twice. Both
    passes see the same samples, except that the decoder omits the final
    feature column. Use the decoder's padding for both. The cache lives only
    until this one generator is consumed, including on failures.
    """
    if not isinstance(model_class, type) or not hasattr(model_class, "encode"):
        return model_class

    class ShortClipModel(model_class):
        _first_window = ContextVar("whisper_first_window", default=None)

        def transcribe(self, audio, **options):
            if (
                options.get("language") is not None
                or not options.get("without_timestamps")
                or options.get("vad_filter")
                or not isinstance(audio, np.ndarray)
                or audio.size > PROVIDER_SAMPLE_RATE * 25
            ):
                return super().transcribe(audio, **options)
            token = self._first_window.set({})
            try:
                segments, info = super().transcribe(audio, **options)
                return list(segments), info
            finally:
                self._first_window.reset(token)

        def detect_language(self, *args, **kwargs):
            features = kwargs.get("features")
            if (
                self._first_window.get() is not None
                and isinstance(features, np.ndarray)
                and features.shape[-1] > 1
            ):
                kwargs["features"] = features[..., :-1]
            return super().detect_language(*args, **kwargs)

        def encode(self, features):
            window = self._first_window.get()
            if window is None:
                return super().encode(features)
            if "features" in window:
                if np.array_equal(features, window["features"]):
                    return window["encoded"]
                return super().encode(features)
            encoded = super().encode(features)
            window.update(features=features, encoded=encoded)
            return encoded

    return ShortClipModel


class FasterWhisperBackend:
    """Lazy backend adapter; import and model resolution occur only on load."""

    def load_model(
        self,
        configuration: FasterWhisperProviderConfiguration,
    ) -> _WhisperModelProtocol:
        module = cast(
            _FasterWhisperModuleProtocol,
            import_module("faster_whisper"),
        )
        return cast(
            _WhisperModelProtocol,
            _short_clip_model(module.WhisperModel)(
                configuration.model_name,
                local_files_only=configuration.local_files_only,
                device="cpu",
                compute_type="int8",
                cpu_threads=configuration.cpu_threads,
                download_root=(
                    str(configuration.cache_directory)
                    if configuration.cache_directory is not None
                    else None
                ),
            ),
        )


class FasterWhisperSTTProvider:
    """Own one explicitly loaded local faster-whisper model."""

    def __init__(
        self,
        configuration: FasterWhisperProviderConfiguration | None = None,
        backend: FasterWhisperBackendProtocol | None = None,
    ) -> None:
        self._configuration = configuration or FasterWhisperProviderConfiguration()
        self._backend = backend or FasterWhisperBackend()
        self._model: _WhisperModelProtocol | None = None

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def model_name(self) -> str:
        return self._configuration.model_name

    def set_preferred_language(self, value: str) -> None:
        """Apply to the next recognition request without reloading the model."""
        from dataclasses import replace

        self._configuration = replace(
            self._configuration, preferred_language=None if value == "auto" else value
        )

    def load(self) -> None:
        """Explicitly resolve and load the configured local model once."""
        if self._model is not None:
            return
        try:
            self._model = self._backend.load_model(self._configuration)
        except Exception as error:
            raise ModelUnavailableError(
                "Local STT model could not be loaded",
                technical_detail=f"{type(error).__name__}: {error}",
                user_safe_explanation="The local speech model is unavailable.",
                source_module=__name__,
                cause=error,
            ) from error

    def transcribe(
        self,
        request: STTTranscriptionRequest,
    ) -> STTTranscriptionResult:
        """Synchronously transcribe supplied in-memory PCM audio."""
        if not isinstance(request, STTTranscriptionRequest):
            raise ValidationError(
                "Transcription requires an STTTranscriptionRequest",
                source_module=__name__,
            )
        if self._model is None:
            raise ModelUnavailableError(
                "Local STT model is not loaded",
                user_safe_explanation="The local speech model is not ready.",
                source_module=__name__,
            )
        try:
            audio = _convert_pcm_to_provider_audio(request)
            # Dictation bypasses hands-free endpointing. Avoid a full model pass
            # and hallucinated words on a muted input or a constant DC offset.
            if not audio.size or np.ptp(audio) < 0.001:
                return STTTranscriptionResult(
                    transcript="",
                    detected_language=None,
                    language_confidence=None,
                    duration_seconds=request.duration_seconds,
                    provider_name=PROVIDER_NAME,
                    model_name=self.model_name,
                    correlation_id=request.correlation_id,
                )
            language = request.language_hint or self._configuration.preferred_language
            segments, information = self._model.transcribe(
                audio,
                language=language,
                task=request.task.value,
                vad_filter=False,
                without_timestamps=request.duration_seconds <= 25,
                # Supply spelling context only. Never prime action commands or
                # an affirmative response that could be mistaken for consent.
                initial_prompt=(
                    _SPELLING_HINTS.get(language)
                    if request.task.value == "transcribe"
                    else None
                ),
                beam_size=self._configuration.beam_size,
                temperature=float(self._configuration.temperature),
                condition_on_previous_text=(
                    self._configuration.condition_on_previous_text
                ),
            )
            transcript = "".join(segment.text for segment in segments).strip()
            return STTTranscriptionResult(
                transcript=transcript,
                detected_language=(information.language or None),
                language_confidence=(
                    information.language_probability if language is None else None
                ),
                duration_seconds=request.duration_seconds,
                provider_name=PROVIDER_NAME,
                model_name=self.model_name,
                correlation_id=request.correlation_id,
            )
        except Exception as error:
            raise ProviderUnavailableError(
                "Local STT transcription failed",
                technical_detail=f"{type(error).__name__}: {error}",
                user_safe_explanation="Speech could not be transcribed locally.",
                source_module=__name__,
                cause=error,
            ) from error

    def close(self) -> None:
        """Release the provider-owned model reference idempotently."""
        self._model = None


def _convert_pcm_to_provider_audio(
    request: STTTranscriptionRequest,
) -> npt.NDArray[np.float32]:
    samples = np.frombuffer(request.pcm_bytes, dtype="<i2").astype(np.float32)
    samples /= 32_768.0
    if request.channels > 1:
        samples = samples.reshape(-1, request.channels).mean(axis=1, dtype=np.float32)
    if request.sample_rate == PROVIDER_SAMPLE_RATE:
        return np.ascontiguousarray(samples, dtype=np.float32)

    # PyAV ships with faster-whisper. Its low-pass filter prevents a 48 kHz
    # microphone's high-frequency noise from aliasing into the speech band.
    import av

    frame = av.AudioFrame.from_ndarray(samples[None, :], format="flt", layout="mono")
    frame.sample_rate = round(request.sample_rate)
    converter = av.AudioResampler(format="flt", layout="mono", rate=PROVIDER_SAMPLE_RATE)
    frames = converter.resample(frame) + converter.resample(None)
    if not frames:
        return np.empty(0, dtype=np.float32)
    return np.concatenate([output.to_ndarray().reshape(-1) for output in frames])
