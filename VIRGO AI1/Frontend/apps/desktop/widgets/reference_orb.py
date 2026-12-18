"""Native, state-driven playback of the user's three orb reference loops."""

import os
from pathlib import Path
from math import ceil, sin
from time import monotonic

from PySide6.QtCore import QPoint, QRectF, QTimer, QUrl, QThread, Signal, Slot, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget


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

    def __init__(self, assets, parent, modes, side):
        super().__init__(parent)
        self.assets = assets
        self.modes = modes
        self.side = side

    @Slot()
    def stop(self):
        self.requestInterruption()
        self.wait()

    def run(self):
        for mode in self.modes:
            if self.isInterruptionRequested():
                return
            frames = []
            try:
                import av

                with av.open(str(self.assets / f"{mode}.mp4")) as video:
                    stream = video.streams.video[0]
                    stream.thread_count = 1
                    source_fps = float(stream.average_rate or 24)
                    fps = min(24.0, source_fps)
                    last_sample = -1
                    for frame_index, frame in enumerate(video.decode(stream)):
                        if self.isInterruptionRequested():
                            return
                        sample = int(frame_index * fps / source_fps)
                        if sample == last_sample:
                            continue
                        last_sample = sample
                        rgb = frame.reformat(width=self.side, height=self.side, format="bgra")
                        plane = rgb.planes[0]
                        frames.append(QImage(memoryview(plane), self.side, self.side,
                                             plane.line_size, QImage.Format.Format_RGB32).copy())
                if not frames:
                    raise ValueError("Empty animation")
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
    clicked = Signal()
    double_clicked = Signal()
    dragged = Signal(QPoint)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._drag_moved = False
            if self.draggable:
                window = self.window()
                self._drag_offset = (
                    self._press_global - window.frameGeometry().topLeft()
                )
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            window = self.window()
            current = event.globalPosition().toPoint()
            if not self._drag_moved:
                distance = current - self._press_global
                if distance.manhattanLength() < QApplication.startDragDistance():
                    event.accept()
                    return
                self._drag_moved = True
            target = current - self._drag_offset
            screen = QGuiApplication.screenAt(target + window.rect().center())
            screen = screen or QGuiApplication.primaryScreen()
            area = screen.availableGeometry() if screen else window.geometry()
            window.move(
                max(area.left(), min(target.x(), area.right() - window.width() + 1)),
                max(area.top(), min(target.y(), area.bottom() - window.height() + 1)),
            )
            self.dragged.emit(window.pos())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            dragged = self._drag_moved
            self._drag_offset = None
            if not dragged:
                self._click_timer.start()
            if self.draggable:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self._click_timer.stop()
        self.double_clicked.emit()
        event.accept()

    def _emit_click(self):
        self.clicked.emit()

    def sizeHint(self):
        return self.minimumSize()

    def __init__(self):
        super().__init__()
        self._drag_offset = None
        self._press_global = QPoint()
        self._drag_moved = False
        self.draggable = False
        self.setStyleSheet("background: transparent;")
        self.setMinimumSize(220, 220)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.assets = Path(__file__).resolve().parents[1] / "assets" / "orb"
        self.mode = "normal"
        self._state = "idle"
        self._reduced = os.environ.get("VIRGO_REDUCED_MOTION") == "1"
        self._posters = {}
        self._frame = self._poster()
        self._previous = QImage()
        self._fade_started = 0.0
        self._level = 0.0
        self._loops = {}
        self._loop_started = monotonic()
        self._loader = None
        self._failed = set()
        self._shown = False
        self._clock = QTimer(self)
        self._clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock.setSingleShot(True)
        self._clock.timeout.connect(self._advance_loop)
        self.player = None
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(240)
        self._click_timer.timeout.connect(self._emit_click)
        self.set_state("idle")

    def _poster(self):
        if self.mode not in self._posters:
            self._posters[self.mode] = QImage(str(self.assets / f"{self.mode}.png"))
        return self._posters[self.mode]

    def _start_loader(self, modes=("normal", "listening", "thinking"), side=320):
        if self._loader is not None:
            return
        # App ownership permits asynchronous interruption when an orb is
        # hidden or destroyed. Only application shutdown waits for decoding.
        app = QApplication.instance()
        worker = self._loader = _LoopLoader(self.assets, app, modes, side)
        worker.loaded.connect(self._loop_loaded)
        worker.failed.connect(self._loop_failed)
        worker.finished.connect(self._loader_finished)
        worker.finished.connect(worker.deleteLater)
        app.aboutToQuit.connect(worker.stop)
        worker.start(QThread.Priority.LowPriority)

    def _stop_loader(self):
        if self._loader is not None:
            self._loader.stop()

    def _request_loop(self):
        if not self._shown or self._reduced or self.mode in self._failed:
            return
        # Bucket physical pixels so resizing does not enqueue a decode per pixel.
        pixels = min(self.width(), self.height()) * self.devicePixelRatioF()
        side = min(320, max(96, ceil(pixels / 32) * 32))
        cached = self._loops.get(self.mode)
        if not cached or cached[0][0].width() < side:
            self._start_loader((self.mode,), side)

    @Slot()
    def _loader_finished(self):
        self._loader = None
        self._request_loop()

    @Slot(str, str)
    def _loop_failed(self, mode, _message):
        self._failed.add(mode)
        if self.mode == mode and self._shown and not self._reduced:
            self._play_fallback()

    @Slot(str, object, float)
    def _loop_loaded(self, mode, frames, fps):
        self._loops[mode] = (frames, fps)
        if mode == self.mode and self._shown and not self._reduced:
            self._advance_loop()

    def _advance_loop(self):
        if self._reduced or not self._shown:
            return
        now = monotonic()
        if self.mode in self._loops:
            frames, fps = self._loops[self.mode]
            elapsed = (now - self._loop_started) * fps
            self._frame = frames[int(elapsed) % len(frames)]
            # One shared clock for the video, ring and cross-fade. Always
            # schedule against wall time, skipping missed frames under load.
            self._clock.start(max(1, ceil((int(elapsed) + 1 - elapsed) * 1000 / fps)))
        elif self.mode not in self._failed:
            self._clock.start(50)
        if now - self._fade_started >= 0.24:
            self._previous = QImage()
        self.update()

    def _play_fallback(self):
        # Never open a second decoder while the background loader is running.
        if self.player is None:
            os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", ",")
            from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

            self.player = QMediaPlayer(self)
            self.sink = QVideoSink(self)
            self.player.setVideoSink(self.sink)
            self.player.setLoops(QMediaPlayer.Loops.Infinite)
            self.sink.videoFrameChanged.connect(self._receive_frame)
            self.player.errorOccurred.connect(self._media_error)
        self._clock.stop()
        source = QUrl.fromLocalFile(str(self.assets / f"{self.mode}.mp4"))
        if self.player.source() != source:
            self.player.setSource(source)
        self.player.play()

    def _media_error(self, *_):
        self._frame = self._poster()
        self._previous = QImage()
        self.update()

    def _receive_frame(self, frame):
        if not self._shown or self._reduced or self.mode not in self._failed or not frame.isValid():
            return
        current = frame.toImage()
        if current.isNull():
            return
        self._frame = current
        self._advance_loop()

    def set_state(self, state_name):
        self._state = state_name
        self.setAccessibleName("VIRGO orb: " + state_name.replace("_", " "))
        mode = orb_mode(state_name)
        if mode == self.mode:
            return
        self._previous = self._frame if self._shown and not self._reduced else QImage()
        self._fade_started = monotonic()
        self.mode = mode
        self._frame = self._poster()
        if self._shown and not self._reduced:
            self._play_mode()
        self.update()

    def _play_mode(self):
        if self.mode in self._failed:
            self._play_fallback()
            return
        if self.player is not None:
            self.player.pause()
        self._request_loop()
        self._loop_started = monotonic()
        self._advance_loop()

    def _pause_playback(self):
        self._clock.stop()
        self._previous = QImage()
        if self._loader is not None:
            self._loader.requestInterruption()
        if self.player is not None:
            self.player.pause()

    def set_audio_level(self, level):
        level = min(1.0, max(0.0, float(level)))
        if level != self._level:
            self._level = level
            if self._shown and not self._clock.isActive():
                self.update()

    def set_reduced_motion(self, reduced):
        if self._reduced == bool(reduced):
            return
        self._reduced = bool(reduced)
        self._pause_playback()
        self._frame = self._poster()
        if not self._reduced and self._shown:
            self._play_mode()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._request_loop()

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.isWindow():
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height()) * (0.97 + self._level * 0.025)
        target = QRectF(
            (self.width() - size) / 2, (self.height() - size) / 2, size, size
        )
        # The supplied animation has opaque black square corners. Clip those
        # corners so the original orb sits naturally on Virgo's chat surface.
        circle = QPainterPath()
        inset = 0
        orb_rect = target.adjusted(inset, inset, -inset, -inset)
        circle.addEllipse(orb_rect)
        painter.save()
        painter.setClipPath(circle)
        if not self._previous.isNull() and not self._reduced:
            painter.drawImage(target, self._previous)
            painter.setOpacity(min(1, (monotonic() - self._fade_started) / 0.24))
        painter.drawImage(target, self._frame)
        painter.restore()
        painter.setOpacity(1)
        if self._level > 0.015:
            glow = QRadialGradient(orb_rect.center(), orb_rect.width() * 0.52)
            glow.setColorAt(0, QColor(85, 220, 255, int(self._level * 45)))
            glow.setColorAt(1, QColor(0, 0, 0, 0))
            painter.fillRect(target, glow)
        if not self._reduced:
            phase = monotonic() * 2.2
            pulse = (sin(phase) + 1) * 0.5
            if self._state in {"listening", "speaking"}:
                strength = 0.35 + self._level * 0.65
                color = QColor(57, 204, 255)
            elif self.mode == "thinking":
                strength = 0.42 + pulse * 0.28
                color = QColor(167, 128, 255)
            else:
                strength = 0.2 + pulse * 0.22
                color = QColor(122, 137, 255)
            color.setAlpha(int(28 + 72 * strength))
            ring = orb_rect.adjusted(-0.5, -0.5, 0.5, 0.5)
            painter.setPen(QPen(color, 1.2 + strength * 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(ring)
            if self.mode == "thinking":
                arc_color = QColor(63, 211, 255, int(125 + 75 * pulse))
                painter.setPen(QPen(arc_color, 1.8, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap))
                arc_start = int((phase * 180 / 3.14159) % 360 * 16)
                painter.drawArc(ring.adjusted(2, 2, -2, -2), arc_start, 92 * 16)

    def showEvent(self, event):
        super().showEvent(event)
        self._shown = True
        if self.isWindow():
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
            self.setAutoFillBackground(False)
        if not self._reduced:
            self._play_mode()

    def hideEvent(self, event):
        self._shown = False
        self._pause_playback()
        self._click_timer.stop()
        super().hideEvent(event)
