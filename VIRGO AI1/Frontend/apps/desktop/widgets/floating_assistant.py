"""Always-on-top desktop prompt bar paired with Virgo's existing orb."""

from __future__ import annotations

from math import ceil

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon, QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def _line_icon(path: str, *, color: str = "#f4f3f7") -> QIcon:
    source = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(source.encode("utf-8"))
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class _QuickPrompt(QPlainTextEdit):
    submitted = Signal()
    cancelled = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.submitted.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class FloatingAssistantPanel(QWidget):
    """A frameless desktop panel that keeps the orb and quick chat together."""

    message_submitted = Signal(str)
    new_chat_requested = Signal()
    microphone_requested = Signal(bool)
    speaker_mute_requested = Signal(bool)

    def __init__(self, orb: QWidget, parent=None) -> None:
        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(parent, flags)
        self.setObjectName("floatingAssistantPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Virgo floating assistant")
        self._chat_enabled = False
        self._busy = False
        self._has_reply = False

        self.orb = orb
        self.orb.setParent(self)
        # WA_TranslucentBackground belongs on top-level windows. Applying it
        # to this child creates a black rectangular native surface on Windows.
        self.orb.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.orb.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        self.orb.setAutoFillBackground(False)
        self.orb.draggable = True
        self.orb.setToolTip("Drag the orb to move Virgo · Click to switch bar · Double-click to type")
        self.orb.setAccessibleName("Virgo floating orb; drag to move")

        root = QHBoxLayout(self)
        self._root_layout = root
        root.setContentsMargins(5, 5, 5, 5)
        root.setSpacing(10)

        self.surface = QFrame(self)
        self.surface.setObjectName("floatingPromptSurface")
        self.surface.setStyleSheet("""
            QFrame#floatingPromptSurface {
                background: rgba(18, 19, 26, 246);
                border: 1px solid rgba(154, 138, 224, 118);
                border-radius: 25px;
            }
            QLabel#floatingReplyPreview {
                color: #c5bfd4;
                background: transparent;
                border: none;
                font-size: 11px;
                padding: 1px 4px 2px 4px;
            }
            QPlainTextEdit#floatingPromptInput {
                color: #f5f3fa;
                background: transparent;
                border: none;
                selection-background-color: #7662c9;
                font-size: 13px;
                padding: 7px 4px 5px 4px;
            }
            QPushButton#floatingSendButton {
                color: #17131f;
                background: #b49aff;
                border: none;
                border-radius: 17px;
                font-size: 16px;
                font-weight: 700;
                min-width: 34px;
                max-width: 34px;
                min-height: 34px;
                max-height: 34px;
            }
            QPushButton#floatingSendButton:hover { background: #c8b6ff; }
            QPushButton#floatingSendButton:disabled { background: #464252; color: #9c96a8; }
        """)
        surface_layout = QVBoxLayout(self.surface)
        surface_layout.setContentsMargins(10, 7, 8, 7)
        surface_layout.setSpacing(2)

        self.preview = QLabel("Ready · Ask Virgo from anywhere")
        self.preview.setObjectName("floatingReplyPreview")
        self.preview.setWordWrap(False)
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview.setToolTip("Virgo's latest reply appears here")
        self.preview.hide()
        surface_layout.addWidget(self.preview)

        composer = QHBoxLayout()
        composer.setContentsMargins(0, 0, 0, 0)
        composer.setSpacing(7)
        self.new_chat_button = QPushButton("+", self.surface)
        self.new_chat_button.setObjectName("floatingNewChatButton")
        self.new_chat_button.setAccessibleName("Start a new Virgo chat")
        self.new_chat_button.setToolTip("Start new chat")
        self.new_chat_button.setStyleSheet("""
            QPushButton#floatingNewChatButton {
                color: #f4f1fa;
                background: rgba(255, 255, 255, 18);
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 15px;
                font-size: 18px;
                min-width: 30px;
                max-width: 30px;
                min-height: 30px;
                max-height: 30px;
            }
            QPushButton#floatingNewChatButton:hover { background: rgba(255, 255, 255, 32); }
        """)
        self.new_chat_button.clicked.connect(self._handle_new_chat)
        composer.addWidget(self.new_chat_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.input = _QuickPrompt(self.surface)
        self.input.setObjectName("floatingPromptInput")
        self.input.setAccessibleName("Quick message to Virgo")
        self.input.setPlaceholderText("Start new chat")
        self.input.setTabChangesFocus(True)
        self.input.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.input.setMinimumHeight(34)
        self.input.setMaximumHeight(84)
        self.input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.input.textChanged.connect(self._fit_input)
        self.input.submitted.connect(self.submit)
        self.input.cancelled.connect(lambda: self.set_desktop_mode("controls"))
        composer.addWidget(self.input, 1, Qt.AlignmentFlag.AlignVCenter)

        self.send_button = QPushButton("↑", self.surface)
        self.send_button.setObjectName("floatingSendButton")
        self.send_button.setAccessibleName("Send quick message to Virgo")
        self.send_button.setToolTip("Send · Enter (Shift+Enter for a new line · Esc for orb bar)")
        self.send_button.clicked.connect(self.submit)
        self.input.setEnabled(False)
        self.send_button.setEnabled(False)
        composer.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        surface_layout.addLayout(composer)
        root.addWidget(self.surface, 1, Qt.AlignmentFlag.AlignVCenter)
        self.orb.setFixedSize(56, 56)
        root.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignVCenter)

        self.control_surface = QFrame(self)
        self.control_surface.setObjectName("floatingVoiceControls")
        self.control_surface.setStyleSheet("""
            QFrame#floatingVoiceControls {
                background: rgba(14, 15, 21, 248);
                border: 1px solid rgba(164, 148, 228, 78);
                border-radius: 30px;
            }
            QPushButton#floatingRoundControl {
                background: transparent;
                border: none;
                border-radius: 18px;
                min-width: 36px; max-width: 36px;
                min-height: 36px; max-height: 36px;
            }
            QPushButton#floatingRoundControl:hover { background: rgba(255, 255, 255, 22); }
            QPushButton#floatingRoundControl:checked { background: rgba(143, 112, 245, 72); }
            QPushButton#floatingMicControl {
                background: transparent;
                border: none;
                border-radius: 18px;
                min-width: 36px; max-width: 36px;
                min-height: 36px; max-height: 36px;
            }
            QPushButton#floatingMicControl:hover { background: rgba(255, 255, 255, 22); }
            QPushButton#floatingMicControl:checked { background: rgba(57, 204, 255, 42); }
            QPushButton#floatingSpeakerControl {
                background: transparent;
                border: none;
                border-radius: 18px;
                min-width: 36px; max-width: 36px;
                min-height: 36px; max-height: 36px;
            }
            QPushButton#floatingSpeakerControl:hover { background: rgba(255, 255, 255, 22); }
            QPushButton#floatingSpeakerControl:checked { background: rgba(245, 118, 128, 42); }
            QFrame#floatingControlDivider { background: rgba(255, 255, 255, 34); max-width: 1px; }
        """)
        controls_layout = QHBoxLayout(self.control_surface)
        controls_layout.setContentsMargins(12, 6, 12, 6)
        controls_layout.setSpacing(8)
        self.edit_button = QPushButton(self.control_surface)
        self.edit_button.setObjectName("floatingRoundControl")
        self.edit_button.setIcon(_line_icon("M12 20h9 M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4z"))
        self.edit_button.setAccessibleName("Open quick message")
        self.edit_button.setToolTip("Write a message")
        self.edit_button.clicked.connect(lambda: self.set_desktop_mode("prompt", focus=True))
        controls_layout.addWidget(self.edit_button)

        self.control_mic_button = QPushButton(self.control_surface)
        self.control_mic_button.setObjectName("floatingMicControl")
        self.control_mic_button.setCheckable(True)
        self.control_mic_button.setAccessibleName("Toggle microphone")
        self.control_mic_button.setToolTip("Toggle microphone")
        self.control_mic_button.toggled.connect(self.microphone_requested.emit)
        controls_layout.addWidget(self.control_mic_button)

        divider = QFrame(self.control_surface)
        divider.setObjectName("floatingControlDivider")
        divider.setFixedSize(1, 26)
        controls_layout.addWidget(divider)

        self.speaker_button = QPushButton(self.control_surface)
        self.speaker_button.setObjectName("floatingSpeakerControl")
        self.speaker_button.setCheckable(True)
        self.speaker_button.setAccessibleName("Mute Virgo speech output")
        self.speaker_button.setToolTip("Mute or unmute Virgo speech")
        self.speaker_button.toggled.connect(self.speaker_mute_requested.emit)
        controls_layout.addWidget(self.speaker_button)
        controls_layout.insertWidget(2, self.orb, 0, Qt.AlignmentFlag.AlignVCenter)
        self.orb.setFixedSize(48, 48)

        self.control_stack = QWidget(self)
        self.control_stack.setObjectName("floatingControlStack")
        stack_layout = QVBoxLayout(self.control_stack)
        stack_layout.setContentsMargins(0, 0, 0, 0)
        stack_layout.setSpacing(8)

        self.activity_chip = QFrame(self.control_stack)
        self.activity_chip.setObjectName("floatingActivityChip")
        self.activity_chip.setFixedSize(276, 40)
        self.activity_chip.setStyleSheet("""
            QFrame#floatingActivityChip {
                background: rgba(20, 21, 28, 246);
                border: 1px solid rgba(154, 138, 224, 118);
                border-radius: 20px;
            }
            QLabel#floatingActivityLabel {
                color: #d6d0e6;
                background: transparent;
                border: none;
                font-size: 12px;
                padding: 0 14px;
            }
        """)
        activity_layout = QHBoxLayout(self.activity_chip)
        activity_layout.setContentsMargins(0, 0, 0, 0)
        self.activity_label = QLabel("Running command", self.activity_chip)
        self.activity_label.setObjectName("floatingActivityLabel")
        self.activity_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.activity_label.setAccessibleName("Current Virgo activity")
        self.activity_label.setToolTip("Virgo's current activity")
        activity_layout.addWidget(self.activity_label)
        stack_layout.addWidget(self.activity_chip, 0, Qt.AlignmentFlag.AlignHCenter)
        stack_layout.addWidget(self.control_surface, 0, Qt.AlignmentFlag.AlignHCenter)
        self.control_surface.setFixedSize(224, 60)
        self._activity_visible = False
        self.activity_chip.hide()

        self._set_microphone_icon(False)
        self._set_speaker_icon(False)

        self._mode = "desktop"
        self._desktop_mode = "controls"
        self._fit_input()
        self.set_desktop_mode("controls")
        self.setToolTip("Virgo stays available above your other windows")

    def _handle_new_chat(self) -> None:
        self._has_reply = False
        self.preview.setText("Ready · Ask Virgo from anywhere")
        self.preview.hide()
        if self._mode == "desktop" and self._desktop_mode == "prompt":
            self._size_prompt_mode()
        self.new_chat_requested.emit()

    def _fit_input(self) -> None:
        line_height = self.input.fontMetrics().lineSpacing()
        measured = self.input.document().documentLayout().documentSize().height()
        line_count = max(self.input.document().blockCount(), ceil(measured / max(1, line_height)))
        if not self.input.toPlainText():
            line_count = 1
        self.input.setFixedHeight(min(84, max(34, line_count * line_height + 14)))
        if self._mode == "desktop" and self._desktop_mode == "prompt":
            self._size_prompt_mode()
            self.place_near(self.pos())

    def submit(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or not self.send_button.isEnabled():
            return
        self.input.clear()
        self.message_submitted.emit(text)

    def set_chat_enabled(self, enabled: bool) -> None:
        self._chat_enabled = bool(enabled)
        available = self._chat_enabled and not self._busy
        self.input.setEnabled(available)
        self.send_button.setEnabled(available)
        if enabled:
            self.input.setPlaceholderText("Start new chat")
        else:
            self.preview.setText("Virgo is getting ready…")

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        enabled = self._chat_enabled and not self._busy
        self.input.setEnabled(enabled)
        self.send_button.setEnabled(enabled)
        if busy:
            self.preview.setText("Virgo is working…")
            self.set_activity_status("Running command", True)
        else:
            if self.preview.text() == "Virgo is working…":
                self.preview.setText("Ready · Start new chat")
            self.set_activity_status("", False)
        if self._mode == "desktop" and self._desktop_mode == "prompt":
            self._size_prompt_mode()

    def set_activity_status(self, message: str, active: bool) -> None:
        self._activity_visible = bool(active)
        full_message = " ".join(str(message).split()) or "Running command"
        self.activity_label.setToolTip(full_message)
        max_width = max(80, self.activity_chip.width() - 30)
        self.activity_label.setText(
            self.activity_label.fontMetrics().elidedText(
                full_message, Qt.TextElideMode.ElideRight, max_width
            )
        )
        self.activity_chip.setVisible(self._activity_visible)
        if self._mode == "desktop" and self._desktop_mode == "controls":
            self._size_controls_mode()

    def _size_controls_mode(self) -> None:
        self.setFixedSize(286, self.control_stack.sizeHint().height() + 10)
        self.adjustSize()

    def _size_prompt_mode(self) -> None:
        self.preview.setVisible(self._has_reply or self._busy)
        self.surface.adjustSize()
        self.setFixedSize(390, max(66, min(140, self.layout().sizeHint().height())))

    def show_reply(self, text: str) -> None:
        compact = " ".join(str(text).split())
        if len(compact) > 100:
            compact = compact[:97].rstrip() + "…"
        if compact:
            self._has_reply = True
            self.preview.setText(compact)
            self.preview.setToolTip(str(text))
            if self._mode == "desktop" and self._desktop_mode == "prompt":
                self._size_prompt_mode()

    def focus_input(self) -> None:
        self.set_desktop_mode("prompt", focus=True)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def set_desktop_mode(self, mode: str | None = None, *, focus: bool = False) -> None:
        self._mode = "desktop"
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, False)
        target = self._desktop_mode if mode is None else mode
        self._desktop_mode = target if target in {"prompt", "controls"} else "controls"
        if self._desktop_mode == "controls":
            self._root_layout.removeWidget(self.surface)
            self.surface.hide()
            self._root_layout.removeWidget(self.orb)
            if self.orb.parentWidget() is not self.control_surface:
                self.orb.setParent(self.control_surface)
                self.control_surface.layout().insertWidget(
                    2, self.orb, 0, Qt.AlignmentFlag.AlignVCenter
                )
            self._root_layout.removeWidget(self.control_stack)
            self._root_layout.addWidget(
                self.control_stack, 0, Qt.AlignmentFlag.AlignCenter
            )
            self.control_stack.show()
            self.control_surface.show()
            self.orb.setFixedSize(48, 48)
            self.activity_chip.setVisible(self._activity_visible)
            self._size_controls_mode()
        else:
            self._root_layout.removeWidget(self.control_stack)
            self.control_stack.hide()
            self.control_surface.hide()
            if self.orb.parentWidget() is self.control_surface:
                self.control_surface.layout().removeWidget(self.orb)
                self.orb.setParent(self)
            self._root_layout.removeWidget(self.surface)
            self._root_layout.removeWidget(self.orb)
            self._root_layout.addWidget(self.surface, 1, Qt.AlignmentFlag.AlignVCenter)
            self._root_layout.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignVCenter)
            self.surface.show()
            self.orb.setFixedSize(56, 56)
            self._size_prompt_mode()
        self.orb.draggable = True
        if focus and self._desktop_mode == "prompt":
            self.input.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def toggle_desktop_mode(self) -> None:
        self.set_desktop_mode("controls" if self._desktop_mode == "prompt" else "prompt")

    def set_microphone_enabled(self, enabled: bool) -> None:
        with QSignalBlocker(self.control_mic_button):
            self.control_mic_button.setChecked(bool(enabled))
        self._set_microphone_icon(bool(enabled))

    def _set_microphone_icon(self, enabled: bool) -> None:
        path = (
            "M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z "
            "M5 10v1a7 7 0 0 0 14 0v-1 M12 18v4 M9 22h6"
        )
        if not enabled:
            path += " M4 4l16 16"
        self.control_mic_button.setIcon(
            _line_icon(path, color="#63d7ff" if enabled else "#d8d5e2")
        )
        self.control_mic_button.setAccessibleName(
            "Mute microphone" if enabled else "Unmute microphone"
        )

    def set_speaker_muted(self, muted: bool) -> None:
        with QSignalBlocker(self.speaker_button):
            self.speaker_button.setChecked(bool(muted))
        self._set_speaker_icon(bool(muted))

    def _set_speaker_icon(self, muted: bool) -> None:
        path = "M3 9v6h4l5 4V5L7 9z M16 9a5 5 0 0 1 0 6 M19 6a9 9 0 0 1 0 12"
        if muted:
            path += " M4 4l16 16"
        self.speaker_button.setIcon(
            _line_icon(path, color="#ff9aa4" if muted else "#f4f3f7")
        )
        self.speaker_button.setAccessibleName(
            "Unmute Virgo speech output" if muted else "Mute Virgo speech output"
        )

    def set_workspace_orb_mode(self) -> None:
        self._mode = "workspace"
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        self._root_layout.removeWidget(self.control_stack)
        self.control_stack.hide()
        self.activity_chip.hide()
        self.control_surface.hide()
        if self.orb.parentWidget() is self.control_surface:
            self.control_surface.layout().removeWidget(self.orb)
            self.orb.setParent(self)
        self._root_layout.removeWidget(self.surface)
        self._root_layout.removeWidget(self.orb)
        self.surface.hide()
        self._root_layout.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignCenter)
        self.orb.draggable = False
        self.orb.setFixedSize(84, 84)
        self.setFixedSize(96, 96)

    def place_near(self, global_position=None) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        position = global_position
        if position is None:
            area = QGuiApplication.primaryScreen().availableGeometry()
            position = area.bottomRight() - self.rect().bottomRight() - QPoint(28, 32)
        point = position + self.rect().topLeft()
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = max(area.left(), min(position.x(), area.right() - self.width() + 1))
        y = max(area.top(), min(position.y(), area.bottom() - self.height() + 1))
        self.move(x, y)

    def paintEvent(self, event):
        del event
        # Clear the transparent top-level backing store so no square surface is
        # left behind the video orb on Windows compositors.
        from PySide6.QtGui import QPainter

        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.end()

