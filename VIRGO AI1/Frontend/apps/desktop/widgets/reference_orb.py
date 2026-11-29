"""Native, state-driven playback of the user's three orb reference loops."""

import os
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QRectF, QTimer, QUrl, QThread, Signal, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QRadialGradient
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QApplication, QWidget


def orb_mode(state: str) -> str:
    if state == "listening":
        return "listening"
    if state in {
        "processing_speech",
        "thinking",
        "planning",
        "researching",
        "working",
        "verifying",
    }:
        return "thinking"
    return "normal"


class _LoopLoader(QThread):
    loaded = Signal(str, object, float)
    failed = Signal(str, str)

    def __init__(self, assets, parent):
        super().__init__(parent)
        self.assets = assets

    def run(self):
        import av

        for mode in ("normal", "listening", "thinking"):
            frames = []
            try:
                with av.open(str(self.assets / f"{mode}.mp4")) as video:
                    stream = video.streams.video[0]
                    source_fps = float(stream.average_rate or 24)
                    fps = min(18.0, source_fps)
                    last_sample = -1
                    for frame_index, frame in enumerate(video.decode(stream)):
                        if self.isInterruptionRequested():
                            return
                        sample = int(frame_index * fps / source_fps)
                        if sample == last_sample:
                            continue
                        last_sample = sample
                        rgb = frame.reformat(width=320, height=320, format="rgb24")
                        frames.append(QImage(bytes(rgb.planes[0]), 320, 320,
                                             rgb.planes[0].line_size,
                                             QImage.Format.Format_RGB888).copy())
                # Overlap the tail and head so the clip boundary never snaps.
                overlap = min(6, len(frames) // 4)
                for index in range(overlap):
                    blended = frames[-overlap + index].copy()
                    painter = QPainter(blended)
                    painter.setOpacity((index + 1) / overlap)
                    painter.drawImage(0, 0, frames[index])
                    painter.end()
                    frames[-overlap + index] = blended
                self.loaded.emit(mode, frames[overlap:], fps)
            except Exception as exc:
                # Keep native media playback available if decoding fails.
                self.failed.emit(mode, f"{type(exc).__name__}: {exc}")


class ReferenceOrbWidget(QWidget):
    double_clicked = Signal()

    def mousePressEvent(self, event):
        if self.isWindow() and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            point = event.globalPosition().toPoint()
            area = (QApplication.screenAt(point) or self.screen()).availableGeometry()
            target = point - self._drag_offset
            self.move(max(area.left(), min(target.x(), area.right() - self.width() + 1)),
                      max(area.top(), min(target.y(), area.bottom() - self.height() + 1)))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None:
            self._drag_offset = None
            if self.isWindow():
                self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.double_clicked.emit()
        event.accept()

    def __init__(self):
        super().__init__()
        self._drag_offset = None
        # Small orb loops use CPU decoding; keep scarce VRAM for local inference.
        os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", ",")
        os.environ.setdefault("QT_FFMPEG_ENCODING_HW_DEVICE_TYPES", ",")
        os.environ.setdefault("QT_DISABLE_HW_TEXTURES_CONVERSION", "1")
        self.setMinimumSize(220, 220)
        self.assets = Path(__file__).resolve().parents[1] / "assets" / "orb"
        self.mode = "normal"
        self._state = "idle"
        self._reduced = os.environ.get("VIRGO_REDUCED_MOTION") == "1"
        self._frame = QImage(str(self.assets / "normal.png"))
        self._previous = QImage()
        self._fade_started = 0.0
        self._level = 0.0
        self._loops = {}
        self._loop_started = monotonic()
        self._loader = None
        self._clock = QTimer(self)
        self._clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock.setInterval(16)
        self._clock.timeout.connect(self._advance_loop)
        self._pending_frame = False
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.sink.videoFrameChanged.connect(self._receive_frame)
        self.player.errorOccurred.connect(self._media_error)
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(16)
        self._fade_timer.timeout.connect(self._animate)
        self.set_state("idle")

    def _start_loader(self):
        if self._loader is None:
            self._loader = _LoopLoader(self.assets, self)
            self._loader.loaded.connect(self._loop_loaded)
            self._loader.start()
            from PySide6.QtWidgets import QApplication
            QApplication.instance().aboutToQuit.connect(self._stop_loader)

    def _stop_loader(self):
        if self._loader is not None:
            self._loader.requestInterruption()
            self._loader.wait()

    def _loop_loaded(self, mode, frames, fps):
        if not frames:
            return
        self._loops[mode] = (frames, fps)
        if mode == self.mode and self.isVisible() and not self._reduced:
            self._play_mode()

    def _advance_loop(self):
        if self.mode not in self._loops or self._reduced:
            return
        frames, fps = self._loops[self.mode]
        index = int((monotonic() - self._loop_started) * fps) % len(frames)
        self._frame = frames[index]
        if self._pending_frame:
            self._pending_frame = False
            self._fade_started = monotonic()
            self._fade_timer.start()
        self.update()

    def _media_error(self, *_):
        self._frame = QImage(str(self.assets / f"{self.mode}.png"))
        self.update()

    def _receive_frame(self, frame):
        if self._clock.isActive() or not frame.isValid():
            return
        current = frame.toImage()
        if current.isNull():
            return
        if self._pending_frame:
            self._pending_frame = False
            self._fade_started = monotonic()
            self._fade_timer.start()
        self._frame = current
        self.update()

    def set_state(self, state_name):
        self._state = state_name
        self.setAccessibleName("VIRGO orb: " + state_name.replace("_", " "))
        mode = orb_mode(state_name)
        if mode == self.mode and (self._clock.isActive() or not self.player.source().isEmpty()):
            return
        self._previous = self._frame
        self.mode = mode
        if self._reduced:
            self.player.pause()
            self._frame = QImage(str(self.assets / f"{mode}.png"))
            self._previous = QImage()
        elif self.isVisible():
            self._play_mode()
        self.update()

    def _play_mode(self):
        self._start_loader()
        if self.mode in self._loops:
            self.player.pause()
            self._pending_frame = True
            self._loop_started = monotonic()
            self._clock.start()
            self._advance_loop()
            return
        self._clock.stop()
        source = QUrl.fromLocalFile(str(self.assets / f"{self.mode}.mp4"))
        if self.player.source() != source:
            self._pending_frame = True
            self.player.setSource(source)
        self.player.play()

    def set_audio_level(self, level):
        self._level = min(1.0, max(0.0, float(level)))
        self.update()

    def set_reduced_motion(self, reduced):
        self._reduced = bool(reduced)
        self._clock.stop()
        self.player.pause()
        self._frame = QImage(str(self.assets / f"{self.mode}.png"))
        self._previous = QImage()
        if not self._reduced and self.isVisible():
            self._play_mode()
        self.update()

    def _animate(self):
        if monotonic() - self._fade_started >= 0.24:
            self._previous = QImage()
            self._fade_timer.stop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isWindow():
            painter.fillRect(self.rect(), QColor("#101010"))
        else:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        size = min(self.width(), self.height()) * (0.97 + self._level * 0.025)
        target = QRectF(
            (self.width() - size) / 2, (self.height() - size) / 2, size, size
        )
        # The supplied animation has opaque black square corners. Clip those
        # corners so the original orb sits naturally on Virgo's chat surface.
        circle = QPainterPath()
        inset = size * 0.05
        circle.addEllipse(target.adjusted(inset, inset, -inset, -inset))
        painter.save()
        painter.setClipPath(circle)
        if not self._previous.isNull() and not self._reduced:
            painter.drawImage(target, self._previous)
            painter.setOpacity(
                0
                if self._pending_frame
                else min(1, (monotonic() - self._fade_started) / 0.24)
            )
        painter.drawImage(target, self._frame)
        painter.restore()
        painter.setOpacity(1)
        if self._level > 0.015:
            glow = QRadialGradient(target.center(), size * 0.46)
            glow.setColorAt(0, QColor(85, 220, 255, int(self._level * 45)))
            glow.setColorAt(1, QColor(0, 0, 0, 0))
            painter.fillRect(target, glow)

    def showEvent(self, event):
        super().showEvent(event)
        if self.isWindow():
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
            self.setAutoFillBackground(False)
        if not self._reduced:
            self._play_mode()

    def hideEvent(self, event):
        self._clock.stop()
        self.player.pause()
        self._fade_timer.stop()
        super().hideEvent(event)
