"""Qt microphone pump. Capture is bounded and never writes audio to disk."""

from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal

from virgo.capabilities.voice.endpointing import SpeechSegmenter
from virgo.contracts.errors import VirgoError
from virgo.contracts.models import MicrophoneCaptureConfiguration


class HandsFreeMicrophone(QObject):
    utterance = Signal(object)
    speech_started = Signal()
    level = Signal(float)
    failed = Signal(str)

    def __init__(self, capture_factory, parent=None):
        super().__init__(parent)
        self.capture_factory = capture_factory
        self.capture = None
        self.segmenter = SpeechSegmenter()
        self.suspended = False
        self._resume_after = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._poll)

    @property
    def running(self):
        return self.capture is not None

    def start(self, device):
        self.stop()
        capture = self.capture_factory(
            MicrophoneCaptureConfiguration(
                device_id=device.device_id,
                sample_rate=device.default_sample_rate,
                channels=1,
                block_size=max(256, int(device.default_sample_rate * 0.03)),
                maximum_buffered_chunks=64,
            )
        )
        try:
            capture.open()
            capture.start()
        except Exception:
            capture.close()
            raise
        self.capture = capture
        self.segmenter.reset()
        self._timer.start()

    def suspend(self, enabled):
        was_suspended = self.suspended
        if was_suspended != enabled:
            self.segmenter.reset()
        self.suspended = enabled
        if was_suspended and not enabled:
            self._resume_after = monotonic() + 0.3

    def _poll(self):
        capture = self.capture
        if capture is None:
            return
        try:
            # Bound each GUI tick even if a noisy device fills the input queue.
            for _ in range(64):
                chunk = capture.get_chunk()
                if chunk is None:
                    break
                if self.suspended or monotonic() < self._resume_after:
                    continue
                update = self.segmenter.feed(chunk)
                self.level.emit(update.level)
                if update.started:
                    self.speech_started.emit()
                if update.utterance:
                    self.utterance.emit(update.utterance)
        except (VirgoError, ValueError) as error:
            self.stop()
            self.failed.emit(
                error.user_safe_explanation
                if isinstance(error, VirgoError)
                else "Microphone audio format is unavailable."
            )

    def stop(self):
        self._timer.stop()
        capture, self.capture = self.capture, None
        self.segmenter.reset()
        if capture is not None:
            capture.close()
        self.level.emit(0.0)
