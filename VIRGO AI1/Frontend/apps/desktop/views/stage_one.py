"""Lightweight presentation-only Stage 1 desktop surfaces."""

import os
import re
from collections.abc import Iterable
from math import ceil

from PySide6.QtCore import Qt, QTimer, QSize, QSettings, QPoint, QObject, QEvent
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import (
    QKeySequence,
    QShortcut,
    QBrush,
    QIcon,
    QPixmap,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTextCursor,
    QTextDocument,
    QTextOption,
    QTextCharFormat,
    QSyntaxHighlighter,
)
from PySide6.QtCore import QRegularExpression, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QMenu,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.widgets.phase_two import (
    ActivityRail,
    NavigationRail,
    WorkflowStepper,
)
from apps.desktop.widgets.reference_orb import ReferenceOrbWidget
from apps.desktop.widgets.floating_assistant import FloatingAssistantPanel


class _CodeHighlighter(QSyntaxHighlighter):
    """Small built-in highlighter for fenced code blocks in chat messages."""

    def __init__(self, document, language: str) -> None:
        super().__init__(document)
        self._rules = []
        for pattern, color in (
            (r"\b(def|class|return|if|else|elif|for|while|import|from|as|try|except|with|async|await|const|let|var|function|new|true|false|null|None)\b", "#d7b78f"),
            (r"\b\d+(?:\.\d+)?\b", "#b5cea8"),
            (r"(?:\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*')", "#ce9178"),
            (r"(#.*$|//.*$)", "#7f8c75"),
        ):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            self._rules.append((QRegularExpression(pattern), fmt))
        self.language = language

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for expression, fmt in self._rules:
            match = expression.globalMatch(text)
            while match.hasNext():
                result = match.next()
                self.setFormat(result.capturedStart(), result.capturedLength(), fmt)


class _MessageText(QTextBrowser):
    """Lay out message text against the current viewport and block resource loading."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("messageMarkdown")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(self._measure)

    def loadResource(self, resource_type, name):
        return None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._measure()

    def _measure(self, *_):
        document = self.document()
        width = max(1, self.viewport().width())
        if document.textWidth() != width:
            document.setTextWidth(width)
        height = max(self.fontMetrics().height(), ceil(document.size().height()))
        if height != self.maximumHeight():
            self.setFixedHeight(max(1, height))


class _ConversationSelection(QObject):
    """Coordinate selections across the text documents in visible message order."""

    def __init__(self, conversation):
        super().__init__(conversation)
        self.conversation = conversation
        self.anchor = None
        self.end = None
        self.dragging = False
        self.global_position = QPoint()
        self.timer = QTimer(self)
        self.timer.setInterval(35)
        self.timer.timeout.connect(self._auto_scroll)
        QApplication.instance().installEventFilter(self)

    def _parts(self):
        parts = []
        for bubble in self.conversation._message_bubbles:
            for index in range(bubble.content.count()):
                widget = bubble.content.itemAt(index).widget()
                if isinstance(widget, (_MessageText, QPlainTextEdit)):
                    parts.append((bubble, widget))
        return parts

    def _hit(self, global_position):
        parts = self._parts()
        if not parts:
            return None
        def distance(item):
            point = item[1].viewport().mapFromGlobal(global_position)
            viewport = item[1].viewport()
            dy = max(0, -point.y(), point.y() - viewport.height())
            return dy
        bubble, widget = min(parts, key=distance)
        point = widget.viewport().mapFromGlobal(global_position)
        point.setY(max(0, min(point.y(), widget.viewport().height() - 1)))
        return bubble, widget, widget.cursorForPosition(point).position()

    def _apply(self):
        parts = self._parts()
        if not self.anchor or not self.end:
            return
        widgets = [widget for _, widget in parts]
        if self.anchor[1] not in widgets or self.end[1] not in widgets:
            self.clear()
            return
        a = (widgets.index(self.anchor[1]), self.anchor[2])
        b = (widgets.index(self.end[1]), self.end[2])
        low, high = sorted((a, b))
        for i, (_, widget) in enumerate(parts):
            cursor = widget.textCursor()
            cursor.clearSelection()
            if low[0] <= i <= high[0]:
                start = low[1] if i == low[0] else 0
                stop = high[1] if i == high[0] else widget.document().characterCount() - 1
                cursor.setPosition(start)
                cursor.setPosition(stop, QTextCursor.MoveMode.KeepAnchor)
            widget.setTextCursor(cursor)

    def clear(self):
        self.anchor = self.end = None
        for _, widget in self._parts():
            cursor = widget.textCursor()
            cursor.clearSelection()
            widget.setTextCursor(cursor)

    def selected_text(self):
        parts = self._parts()
        if not self.anchor or not self.end:
            return ""
        widgets = [widget for _, widget in parts]
        if self.anchor[1] not in widgets or self.end[1] not in widgets:
            return ""
        low, high = sorted(((widgets.index(self.anchor[1]), self.anchor[2]),
                            (widgets.index(self.end[1]), self.end[2])))
        result = []
        previous = None
        for index in range(low[0], high[0] + 1):
            bubble, widget = parts[index]
            cursor = QTextCursor(widget.document())
            cursor.setPosition(low[1] if index == low[0] else 0)
            cursor.setPosition(high[1] if index == high[0] else widget.document().characterCount() - 1,
                               QTextCursor.MoveMode.KeepAnchor)
            value = cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")
            if previous is not None:
                result.append("\n\n" if previous is not bubble else "\n")
            result.append(value)
            previous = bubble
        return "".join(result)

    def select_all(self):
        parts = self._parts()
        if parts:
            self.anchor = (*parts[0], 0)
            self.end = (*parts[-1], parts[-1][1].document().characterCount() - 1)
            self._apply()

    def _auto_scroll(self):
        viewport = self.conversation.chat_scroll.viewport()
        y = viewport.mapFromGlobal(self.global_position).y()
        bar = self.conversation.chat_scroll.verticalScrollBar()
        if y < 24:
            bar.setValue(bar.value() - 20)
        elif y > viewport.height() - 24:
            bar.setValue(bar.value() + 20)
        self.end = self._hit(self.global_position)
        self._apply()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                        QEvent.Type.MouseButtonRelease, QEvent.Type.KeyPress):
            return False
        if kind == QEvent.Type.MouseMove and not self.dragging:
            return False
        # The filter is global so a drag can finish outside the window. Avoid
        # walking the conversation for every keystroke in a composer or the sidebar.
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress):
            if not isinstance(watched, QWidget) or not self.conversation.chat_content.isAncestorOf(watched):
                return False
            if kind == QEvent.Type.KeyPress and not (
                event.matches(QKeySequence.StandardKey.Copy) or event.matches(QKeySequence.StandardKey.SelectAll)
            ):
                return False
            if not any(watched is widget.viewport() or (
                kind == QEvent.Type.KeyPress and watched is widget
            ) for _, widget in self._parts()):
                return False
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                self.clear()
                self.anchor = self.end = self._hit(event.globalPosition().toPoint())
                self.dragging = True
                self.global_position = event.globalPosition().toPoint()
                self.timer.start()
                watched.parentWidget().setFocus()
                return True
            if event.button() == Qt.MouseButton.RightButton:
                menu = QMenu(self.conversation)
                copy = menu.addAction("Copy")
                copy.setEnabled(bool(self.selected_text()))
                copy.triggered.connect(lambda: QApplication.clipboard().setText(self.selected_text()))
                menu.addAction("Select All", self.select_all)
                menu.exec(event.globalPosition().toPoint())
                return True
        if self.dragging and kind == QEvent.Type.MouseMove:
            self.global_position = event.globalPosition().toPoint()
            self.end = self._hit(self.global_position)
            self._apply()
            return True
        if self.dragging and kind == QEvent.Type.MouseButtonRelease:
            self.dragging = False
            self.timer.stop()
            return True
        if kind == QEvent.Type.KeyPress:
            if event.matches(QKeySequence.StandardKey.Copy):
                text = self.selected_text()
                if text:
                    QApplication.clipboard().setText(text)
                return True
            if event.matches(QKeySequence.StandardKey.SelectAll):
                self.select_all()
                return True
        return False


class _CloseFloatingAssistantOnWindowClose(QObject):
    def __init__(self, conversation, floating_assistant: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.conversation = conversation
        self.floating_assistant = floating_assistant

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Close:
            if watched is not self.floating_assistant:
                self.conversation._closing = True
                self.floating_assistant.close()
        elif event.type() == QEvent.Type.Move and watched is not self.floating_assistant:
            if self.conversation._workspace_active and self.conversation.isVisible():
                self.conversation._position_floating_orb()
        elif event.type() == QEvent.Type.WindowActivate:
            if (
                watched is not self.floating_assistant
                or self.floating_assistant._mode == "workspace"
            ):
                self.conversation._set_workspace_active(True)
        elif event.type() == QEvent.Type.WindowDeactivate:
            if watched is self.floating_assistant and self.floating_assistant._mode == "workspace":
                if self.conversation.body.currentIndex() == 0 or not self.conversation.isVisible():
                    return False
            QTimer.singleShot(0, self.conversation._sync_workspace_active_from_focus)
        return False


class _ComposerInput(QPlainTextEdit):
    returnPressed = Signal()
    pastedTextChanged = Signal()
    PASTE_CARD_THRESHOLD = 1000

    def __init__(self, parent):
        super().__init__(parent)
        self._pasted_texts = []
        self.setAccessibleName("Message")
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.textChanged.connect(self._fit)
        self._fit()

    def text(self):
        parts = [self.toPlainText(), *self._pasted_texts]
        return "\n\n".join(part for part in parts if part)

    def insertFromMimeData(self, source):
        if source.hasText() and len(source.text()) >= self.PASTE_CARD_THRESHOLD:
            self._pasted_texts.append(source.text())
            self.pastedTextChanged.emit()
        else:
            super().insertFromMimeData(source)

    def remove_pasted_text(self, index):
        if 0 <= index < len(self._pasted_texts):
            self._pasted_texts.pop(index)
            self.pastedTextChanged.emit()

    def clear(self):
        super().clear()
        self._pasted_texts.clear()
        self.pastedTextChanged.emit()

    def setText(self, text):
        self.setPlainText(text)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        line_height = self.fontMetrics().lineSpacing()
        rows = min(6, max(1, int(self.document().size().height())))
        self.setFixedHeight(max(48, rows * line_height + 14))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.returnPressed.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class _MessageRow(QWidget):
    def __init__(self, bubble):
        super().__init__()
        self.bubble = bubble
        self.user = bubble.role.casefold() == "user"
        self.setObjectName("messageRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if self.user:
            layout.addStretch(1)
        else:
            mark = QLabel()
            mark.setPixmap(_dashboard_icon(
                "M12 2v20 M2 12h20 M5 5l14 14 M19 5 5 19", "#c8b8ff"
            ).pixmap(16, 16))
            mark.setAccessibleName("Virgo")
            mark.setObjectName("assistantMessageMark")
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setFixedSize(28, 28)
            layout.addWidget(mark, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(bubble, 0 if self.user else 1)

    def fit_user_width(self, width):
        if self.user:
            view = self.bubble.content.itemAt(0)
            body = view.widget() if view is not None else None
            metrics = body.fontMetrics() if body is not None else self.bubble.fontMetrics()
            ideal = max((metrics.horizontalAdvance(line) for line in self.bubble.text.splitlines()), default=0)
            self.bubble.setFixedWidth(min(max(1, int(width * 0.82)), max(58, ideal + 36)))

    def resizeEvent(self, event):
        self.fit_user_width(event.size().width())
        super().resizeEvent(event)


class _MessageBubble(QFrame):
    """One selectable, copyable Markdown message and its optional code blocks."""

    _fenced_code = __import__("re").compile(r"\x60\x60\x60([\w+.-]*)\s*\n?(.*?)\x60\x60\x60", __import__("re").S)

    def __init__(self, role: str, text: str = "") -> None:
        super().__init__()
        self.role = role
        self.text = text
        self.setObjectName("userMessage" if role.casefold() == "user" else "assistantMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        outer = QVBoxLayout(self)
        user = role.casefold() == "user"
        outer.setContentsMargins(12 if user else 0, 8, 12 if user else 0, 8)
        outer.setSpacing(4)
        self.copy_button = QPushButton("Copy")
        self.copy_button.setObjectName("copyMessage")
        self.copy_button.setAccessibleName(f"Copy {role} message")
        self.copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.text))
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(45)
        self._render_timer.timeout.connect(self._render)
        self.content = QVBoxLayout()
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(7)
        outer.addLayout(self.content)
        if user:
            self.copy_button.hide()
        else:
            outer.addWidget(self.copy_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self._code_highlighters = []
        self.set_message(text)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("Copy message", self.copy_button.click)
        menu.exec(event.globalPos())

    def set_message(self, text: str, *, streaming: bool = False) -> None:
        self.text = text
        if self.role == "User" and isinstance(self.parentWidget(), _MessageRow):
            self.parentWidget().fit_user_width(self.parentWidget().width())
        if streaming:
            if not self._render_timer.isActive():
                self._render_timer.start()
        else:
            self._render_timer.stop()
            self._render()

    def _render(self) -> None:
        text = self.text
        if self.role.casefold() == "user" or not self._fenced_code.search(text):
            item = self.content.itemAt(0)
            view = item.widget() if self.content.count() == 1 else None
            if isinstance(view, _MessageText):
                self._set_body(view, text)
                return
        while self.content.count():
            item = self.content.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._code_highlighters.clear()
        if self.role.casefold() == "user":
            self._add_markdown(text)
            return
        cursor = 0
        for match in self._fenced_code.finditer(text):
            self._add_markdown(text[cursor:match.start()])
            code = QPlainTextEdit()
            code.setObjectName("messageCode")
            code.setReadOnly(True)
            code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            source = match.group(2)
            code.setPlainText(source.removesuffix("\n"))
            copy = QPushButton("Copy code")
            copy.setObjectName("copyMessage")
            copy.clicked.connect(lambda checked=False, source=source: QApplication.clipboard().setText(source))
            self.content.addWidget(copy, alignment=Qt.AlignmentFlag.AlignRight)
            self._code_highlighters.append(
                _CodeHighlighter(code.document(), match.group(1).lower())
            )
            code.setFixedHeight(min(340, max(54, code.blockCount() * 22 + 28)))
            self.content.addWidget(code)
            cursor = match.end()
        self._add_markdown(text[cursor:])
        if not text:
            self._add_markdown("…")

    def _add_markdown(self, text: str) -> None:
        if not text.strip():
            return
        view = _MessageText()
        self._set_body(view, text)
        self.content.addWidget(view)

    def _set_body(self, view, text):
        if self.role.casefold() == "user":
            view.setPlainText(text)
        else:
            features = (QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                        | QTextDocument.MarkdownFeature.MarkdownNoHTML)
            view.document().setMarkdown(text, features)
        if any("\u0900" <= ch <= "\u097f" for ch in text):
            from PySide6.QtGui import QTextBlockFormat
            cursor = QTextCursor(view.document())
            cursor.select(QTextCursor.SelectionType.Document)
            fmt = QTextBlockFormat()
            fmt.setLineHeight(90, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cursor.mergeBlockFormat(fmt)
        view._measure()


def _label(text: str, style: str = "sectionTitle") -> QLabel:
    label = QLabel(text)
    label.setObjectName(style)
    label.setWordWrap(True)
    return label


def _panel(title: str, *items) -> QFrame:
    """Keep related controls together, preserving controller-owned widgets."""
    panel = QFrame()
    panel.setObjectName("workPanel")
    panel.setAccessibleName(title)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(16, 14, 16, 16)
    layout.setSpacing(10)
    layout.addWidget(_label(title, "panelTitle"))
    for item in items:
        if isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return panel


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    form.setHorizontalSpacing(20)
    form.setVerticalSpacing(10)
    return form


class _LabeledView(QWidget):
    def __init__(self, title: str, description: str, category: str = "Workspace") -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setAccessibleName(title)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 22)
        layout.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(_label(category.upper(), "screenCategory"))
        row.addStretch()
        self.switch_view = QPushButton("Switch view    Ctrl+K")
        self.switch_view.setIcon(_dashboard_icon("M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z", "#b9a8ff"))
        self.switch_view.setObjectName("switchView")
        self.switch_view.setAccessibleName("Switch dashboard")
        row.addWidget(self.switch_view)
        layout.addLayout(row)
        intro = QVBoxLayout()
        intro.setSpacing(4)
        intro.addWidget(_label(title, "screenTitle"))
        intro.addWidget(_label(description, "screenDescription"))
        layout.addLayout(intro)
        self.content_layout = layout


class OnboardingView(_LabeledView):
    def __init__(self) -> None:
        super().__init__(
            "Welcome to Virgo AI",
            "Local-first setup keeps providers and personal data under your control.",
        )
        self.readiness = QListWidget()
        self.continue_button = QPushButton("Continue to Conversation")
        self.continue_button.setObjectName("primary")
        self.content_layout.addWidget(_panel("Device readiness", self.readiness), stretch=1)
        self.content_layout.addWidget(self.continue_button)

    def set_readiness(self, results: Iterable[tuple[str, str]]) -> None:
        self.readiness.clear()
        self.readiness.addItems([f"{name}: {status}" for name, status in results])


class ListeningOrb(QWidget):
    """Compact waveform that follows the existing voice state and audio level."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(190, 190)
        self._state = "idle"
        self._level = 0.0
        self._reduced = False
        self._phase = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(65)

    def _tick(self) -> None:
        self._phase = (self._phase + 1) % 40
        if not self._reduced:
            self.update()

    def set_state(self, state_name: str) -> None:
        self._state = state_name
        self.setAccessibleName("Virgo voice: " + state_name.replace("_", " "))
        self.update()

    def set_audio_level(self, level: float) -> None:
        self._level = max(0.0, min(float(level), 1.0))
        self.update()

    def set_reduced_motion(self, reduced: bool) -> None:
        self._reduced = reduced
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() // 2, self.height() // 2
        painter.setBrush(QColor("#090a0c"))
        painter.setPen(QPen(QColor("#8e8e91"), 2))
        painter.drawEllipse(cx - 92, cy - 92, 184, 184)
        painter.setPen(QPen(QColor("#ffffff"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        heights = (15, 34, 22, 60, 22, 34, 15)
        for index, base in enumerate(heights):
            motion = ((self._phase + index * 7) % 17) / 17 if self._state in {"listening", "speaking"} and not self._reduced else 0
            height = base + int(14 * motion + 12 * self._level)
            x = cx + (index - 3) * 13
            painter.drawLine(x, cy - height // 2, x, cy + height // 2)


def _dashboard_icon(path: str, color: str = "#f5f5f5") -> QIcon:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.7" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(svg.encode("utf-8"))
    icon = QIcon()
    for scale in (1, 2):
        pixmap = QPixmap(24 * scale, 24 * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        icon.addPixmap(pixmap)
    return icon


class _QuickAction(QPushButton):
    """Show the action description only when the dashboard has room."""

    def __init__(self, title, detail, icon):
        super().__init__()
        self.setObjectName("quickAction")
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)
        self.setToolTip(detail)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 7, 10, 7)
        row.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(icon.pixmap(21, 21))
        row.addWidget(mark)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("actionTitle")
        self.detail = QLabel(detail)
        self.detail.setObjectName("actionDetail")
        self.detail.hide()
        for label in (self.title, self.detail):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(label)
        for label in (mark, self.title, self.detail):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addLayout(text, 1)

    def set_large(self, large):
        self.detail.setVisible(large)
        self.setFixedHeight(72 if large else 50)


class _VoiceStatus(QLabel):
    """Keep the home and active chat status in step with controller updates."""

    changed = Signal(str)

    def setText(self, text):
        super().setText(text)
        self.changed.emit(text)


class ConversationView(QWidget):
    """Reference-inspired listening dashboard with controller-compatible controls."""

    quick_message_requested = Signal(str)
    model_requested = Signal(str)
    quick_new_chat_requested = Signal()

    def __init__(self, *, embedded: bool = False) -> None:
        super().__init__()
        self._can_chat = self._can_ptt = self._can_voice = False
        self.setObjectName("voiceFirstDashboard")
        self.transcript = QTextEdit(self)
        self.transcript.setReadOnly(True)
        self.transcript.setObjectName("conversationTranscript")
        self.transcript.setPlaceholderText("Your conversation appears here.")
        self.transcript.setAccessibleName("Conversation history")
        self.transcript.hide()
        self._writing_transcript = False
        self._streaming_assistant = False
        self._streaming_text = ""
        self._streaming_bubble: _MessageBubble | None = None
        self._live_bubbles = {}
        self._message_bubbles: list[_MessageBubble] = []
        self._earlier_messages: list[tuple[str, str]] = []
        self._earlier_button = None
        self._orb_position_timer = QTimer(self)
        self._orb_position_timer.setSingleShot(True)
        self._orb_position_timer.timeout.connect(self._position_floating_orb)
        self._selection = _ConversationSelection(self)
        self.text_input = _ComposerInput(self)
        self.text_input.setObjectName("conversationInput")
        self.text_input.setPlaceholderText("Message Virgo…")
        self.send = QPushButton("", self)
        self.send.setIcon(_dashboard_icon("M3 10 21 3 14 21 11 13 3 10 M11 13 21 3", "#080808"))
        self.send.setObjectName("sendButton")
        self.send.setAccessibleName("Send message")
        self.send.setToolTip("Send message (Enter)")
        self.stop = QPushButton("", self)
        self.stop.setIcon(_dashboard_icon("M6 6H18V18H6Z"))
        self.stop.setAccessibleName("Interrupt response")
        self.stop.setToolTip("Interrupt response (Escape)")
        self.stop.setEnabled(False)
        self.microphone = QPushButton("", self)
        self.microphone.setObjectName("microphoneButton")
        self.microphone.setIcon(_dashboard_icon("M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0z M6 10v1a6 6 0 0 0 12 0v-1 M12 17v4 M9 21h6"))
        self.microphone.setCheckable(True)
        self.microphone.setChecked(False)
        self.microphone.setAccessibleName("Microphone off; click to enable")
        self.dictate = QPushButton("Dictate", self)
        self.dictate.setAccessibleName("Start voice dictation")
        self.dictate.setToolTip("Record speech and insert the transcript into the message box")
        self.end_voice = QPushButton("Start voice", self)
        self.end_voice.setToolTip("Start or end live voice")
        self.reduced_motion = QCheckBox("Reduced motion", self)
        self.core = ReferenceOrbWidget()
        self.floating_assistant = FloatingAssistantPanel(self.core)
        self.floating_assistant.message_submitted.connect(
            self.quick_message_requested.emit
        )
        self.floating_assistant.new_chat_requested.connect(
            self.quick_new_chat_requested.emit
        )
        self.core.clicked.connect(self._handle_orb_click)
        self._floating_lifecycle_filter = _CloseFloatingAssistantOnWindowClose(
            self, self.floating_assistant, self
        )
        self.core.double_clicked.connect(self._focus_active_composer)
        self.core.dragged.connect(self._remember_orb_position)
        self.microphone.toggled.connect(
            self.floating_assistant.set_microphone_enabled
        )
        self.floating_assistant.set_microphone_enabled(self.microphone.isChecked())
        self._orb_expanded = False
        self._floating_owner = None
        # Embedded shells start on Home. Do not show a floating utility
        # window and let it take focus before the main window opens.
        self._workspace_active = embedded
        self._closing = False
        self._desktop_panel_position = None
        self._workspace_orb_position = None
        self.reduced_motion.toggled.connect(self.core.set_reduced_motion)
        self.voice_state = _VoiceStatus("Ready", self)
        self.voice_state.setTextFormat(Qt.TextFormat.PlainText)
        self.voice_state.setWordWrap(True)
        self.voice_state.setObjectName("orbState")
        self.voice_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.voice_mode = QCheckBox(self)
        self.push_to_talk = QPushButton(self)
        self.activity_toggle = QPushButton(self)
        self.activity = ActivityRail()
        self.current_action = QLabel(self)
        self.voice_mode_status = QLabel(self)
        self.push_to_talk_status = QLabel(self)
        for widget in (self.voice_mode, self.push_to_talk, self.activity_toggle, self.activity,
                       self.current_action, self.voice_mode_status, self.push_to_talk_status):
            widget.hide()
        self.focus_card = _InfoCard("", "", "", accent="#ffffff", object_name="hiddenFocus")
        self.focus_card.hide()

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("listeningSidebar")
        self.sidebar.setFixedWidth(238)
        self.sidebar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(14, 14, 14, 14)
        side.setSpacing(3)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(_dashboard_icon(
            "M2 4l9 17 4-8 M8 4l4 8 2-4 M18 2l1.5 4L23 7.5 19.5 9 18 13l-1.5-4L13 7.5 16.5 6z", "#b9a5ff"
        ).pixmap(30, 30))
        brand.setSpacing(9)
        brand.addWidget(logo)
        wordmark = QLabel("Virgo")
        wordmark.setObjectName("listeningBrand")
        brand.addWidget(wordmark)
        brand.addStretch()
        self.switch_view = QPushButton()
        self.switch_view.setObjectName("iconButton")
        self.switch_view.setIcon(_dashboard_icon("M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14 M15 15l6 6", "#c5c5e3"))
        self.switch_view.setAccessibleName("Switch dashboard")
        self.switch_view.setToolTip("Switch dashboard (Ctrl+K)")
        brand.addWidget(self.switch_view)
        side.addLayout(brand)
        side.addSpacing(10)
        self.new_chat = QPushButton("New chat")
        self.new_chat.setIcon(_dashboard_icon("M5 12h14 M12 5v14", "#221839"))
        self.new_chat.setObjectName("newChat")
        side.addWidget(self.new_chat)
        side.addSpacing(7)
        self.nav_buttons = {}
        for label, target, icon in (
            ("Chat", "Conversation", "M3 4h18v12H9l-6 4z"),
            ("Projects", "Projects", "M3 5h8l2 2h8v13H3z"),
            ("Tasks", "Personal AI", "M3 3h18v18H3z M7 12l3 3 7-7"),
            ("Training", "Learning", "M3 18h18 M4 14l5-5 4 4 7-8 M14 5h6v6"),
            ("Memory", "Learning", "M2 8l10-5 10 5-10 5z M2 12l10 5 10-5 M2 16l10 5 10-5"),
            ("Tools", "Creation", "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z"),
            ("Cybersecurity", "Security", "M12 3 20 6v5c0 5-3.4 8.5-8 10-4.6-1.5-8-5-8-10V6z M9 12l2 2 4-4"),
            ("Workspace", "Sessions", "M2 6h8l2 2h10v12H2z"),
            ("Users", "USER", "M12 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8 M4 21c0-4 3-7 8-7s8 3 8 7"),
            ("Settings", "Settings", "M12 2v4 M12 18v4 M2 12h4 M18 12h4 M5 5l3 3 M16 16l3 3 M19 5l-3 3 M8 16l-3 3 M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0"),
        ):
            button = QPushButton(label)
            button.setIcon(_dashboard_icon(icon, "#b8b6df"))
            button.setIconSize(QSize(20, 20))
            button.setObjectName("sideNav")
            button.setProperty("active", target == "Conversation")
            button.setAccessibleName(f"Open {label}")
            descriptions = {
                "Chat": "Ask Virgo questions or continue a conversation.",
                "Projects": "Group chats and project instructions.",
                "Tasks": "See what Virgo is working on.",
                "Training": "Review examples, train Virgo and inspect prior runs.",
                "Memory": "Manage what Virgo remembers.",
                "Tools": "Connect and manage Virgo's abilities.",
                "Cybersecurity": "Check a system you own or are authorized to assess.",
                "Workspace": "Review your conversations and workspaces.",
                "Users": "View users who choose to share task activity.",
                "Settings": "Choose voice, provider, and interface preferences.",
            }
            button.setToolTip(descriptions[label])
            self.nav_buttons[label] = (button, target)
            side.addWidget(button)
        for label in ("Memory", "Cybersecurity", "Workspace"):
            self.nav_buttons[label][0].hide()
        side.addSpacing(8)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: #303247; border: none;")
        side.addWidget(divider)
        recent_heading = QLabel("RECENT CHATS")
        recent_heading.setObjectName("recentHeading")
        side.addWidget(recent_heading)
        self.recent = QListWidget()
        self.recent.setObjectName("recentSessions")
        self.recent.setMinimumHeight(20)
        self.recent.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setAccessibleName("Recent conversations")
        side.addWidget(self.recent, 1)
        self.view_all = QPushButton("All conversations   →")
        self.view_all.setObjectName("plainButton")
        side.addWidget(self.view_all)
        self.profile = QPushButton("Piyush")
        self.profile.setIcon(_dashboard_icon("M12 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8 M4 21c0-4 3-7 8-7s8 3 8 7", "#b7a5ff"))
        self.profile.setToolTip("Profile and settings")
        self.profile.setObjectName("profileButton")
        side.addWidget(self.profile)


        main = QFrame()
        main.setObjectName("listeningMain")
        content = QVBoxLayout(main)
        content.setContentsMargins(20, 10, 20, 14)
        header = QHBoxLayout()
        self.collapse = QPushButton()
        self.collapse.setIcon(_dashboard_icon("M3 4h18v16H3z M9 4v16", "#bfb9dc"))
        self.collapse.setToolTip("Show or hide sidebar")
        self.collapse.setAccessibleName("Toggle navigation")
        self.collapse.setObjectName("iconButton")
        header.addWidget(self.collapse)
        self.chat_heading = QLabel("Chat")
        self.chat_heading.setObjectName("chatHeading")
        header.addWidget(self.chat_heading)
        header.addStretch(1)
        self.copy_chat = QPushButton("Copy chat")
        self.copy_chat.setAccessibleName("Copy entire conversation")
        self.copy_chat.clicked.connect(self._copy_chat)
        self.copy_chat.hide()
        header.addWidget(self.copy_chat)
        self.model_label = QPushButton("Select model")
        self.model_label.setObjectName("modelButton")
        self.model_label.setIcon(_dashboard_icon("M6 9L12 15L18 9"))
        self.model_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.model_menu = QMenu(self.model_label)
        self.model_menu.setMinimumWidth(190)
        self.model_menu.setStyleSheet("""
            QMenu { background: #191b29; border: 1px solid #41435b; color: #eef0fc;
                    padding: 5px; border-radius: 10px; }
            QMenu::item { padding: 10px 18px 10px 28px; border-radius: 6px; }
            QMenu::item:selected { background: #383452; }
            QMenu::item:disabled { color: #9799b4; }
        """)
        self.native_model_action = self.model_menu.addAction("Virgo Native")
        self.gemini_model_action = self.model_menu.addAction("Gemini")
        for action in self.model_menu.actions():
            action.setCheckable(True)
            action.setEnabled(False)
        self.native_model_action.triggered.connect(lambda: self.model_requested.emit("native"))
        self.gemini_model_action.triggered.connect(lambda: self.model_requested.emit("gemini"))
        self.model_label.clicked.connect(self._open_model_menu)
        header.addWidget(self.model_label)
        self.notifications = QPushButton()
        self.notifications.setIcon(_dashboard_icon("M4 17h16l-2-4V9a6 6 0 0 0-12 0v4z M10 20h4"))
        self.notifications.setAccessibleName("System health")
        self.notifications.setObjectName("iconButton")
        header.addWidget(self.notifications)
        content.addLayout(header)
        self.chat_status = QLabel()
        self.chat_status.setTextFormat(Qt.TextFormat.PlainText)
        self.chat_status.setWordWrap(True)
        self.chat_status.setStyleSheet("background: transparent; color: #c5bfd4;")
        self.chat_status.hide()
        content.addWidget(self.chat_status)
        self.body = QStackedWidget()
        self.body.currentChanged.connect(lambda i: self.chat_heading.setText("Chat" if i else "Home"))
        self.chat_heading.setText("Home")
        self.voice_state.changed.connect(self._update_chat_status)
        self.body.currentChanged.connect(lambda _: self._update_chat_status(self.voice_state.text()))
        self.body.currentChanged.connect(lambda index: self.copy_chat.setVisible(index == 1))
        home = QWidget()
        home.setObjectName("listeningHome")
        home_layout = QVBoxLayout(home)
        home_layout.setContentsMargins(5, 4, 5, 6)
        home_layout.addStretch(1)
        center = QVBoxLayout()
        center.setSpacing(6)
        self.home_orb_layout = center
        center.addWidget(self.core, alignment=Qt.AlignmentFlag.AlignHCenter)
        center.addWidget(self.voice_state)
        prompt = _label("How can I help you today?", "listeningPrompt")
        prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.addWidget(prompt)
        subtitle = _label("Type a message or start a voice conversation.", "listeningSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_subtitle = subtitle
        center.addWidget(subtitle)
        home_layout.addLayout(center)
        home_layout.addSpacing(12)
        actions_panel = QWidget()
        actions_panel.setObjectName("quickActionsPanel")
        actions_panel.setStyleSheet("QWidget#quickActionsPanel { background: transparent; }")
        actions_panel.setMaximumWidth(860)
        actions = QGridLayout(actions_panel)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self.quick_actions = {}
        for index, (icon, title, detail, target) in enumerate((("M8 5 2 12 8 19 M16 5l6 7-6 7 M14 3l-4 18", "Write or Fix Code", "Review a change or a fix", "Creation"),
                                            ("M4 4h16v13H4z M4 17l-3 4h22l-3-4", "Desktop Control", "Plan a desktop task", "Personal AI"),
                                            ("M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2c-6 4-6 16 0 20 6-4 6-16 0-20", "Browse the Web", "Start a search in chat", "Web Search"),
                                            ("M2 8l10-5 10 5-10 5z M2 12l10 5 10-5 M2 16l10 5 10-5", "Plan & Manage", "Set a goal or preference", "Personal AI"),
                                            ("M12 3 20 6v5c0 5-3.4 8.5-8 10-4.6-1.5-8-5-8-10V6z M9 12l2 2 4-4", "Check Security", "Review a local project", "Security"),
                                            ("M12 3v18 M3 12h18 M5 5l14 14 M19 5 5 19", "Improve Virgo", "Train, build and review", "Learning")), 1):
            accent = ("#b6a4ff", "#8ec6ff", "#81dfd3", "#f5c681", "#94e8be", "#f4abd7")[index - 1]
            button = _QuickAction(title, detail, _dashboard_icon(icon, accent))
            self.quick_actions[title] = (button, target)
            actions.addWidget(button, (index - 1) // 3, (index - 1) % 3)
        actions_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        actions_row = QHBoxLayout()
        actions_row.addStretch(1)
        actions_row.addWidget(actions_panel, 100)
        actions_row.addStretch(1)
        home_layout.addLayout(actions_row)
        home_layout.addStretch(2)
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setObjectName("chatHistory")
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_scroll.setAccessibleName("Conversation messages")
        self._chat_auto_follow = True
        self._chat_scroll_anchor = 0
        self._adjusting_chat_scroll = False
        self.chat_scroll.verticalScrollBar().rangeChanged.connect(
            self._chat_scroll_range_changed
        )
        self.chat_scroll.verticalScrollBar().valueChanged.connect(
            self._chat_scroll_value_changed
        )
        self.chat_content = QWidget()
        reading_column = QWidget()
        reading_column.setObjectName("readingColumn")
        reading_column.setMaximumWidth(840)
        reading_column.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        columns = QHBoxLayout(self.chat_content)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addStretch(1)
        columns.addWidget(reading_column, 100)
        columns.addStretch(1)
        self.chat_message_layout = QVBoxLayout(reading_column)
        self.chat_message_layout.setContentsMargins(0, 14, 0, 14)
        self.chat_message_layout.setSpacing(10)
        self.chat_message_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_content)
        self.chat_scroll.viewport().setObjectName("chatViewport")
        self.chat_content.setObjectName("chatContent")
        self.chat_content.setAutoFillBackground(True)
        self.chat_page = QWidget()
        self.chat_page.setObjectName("chatPage")
        self.chat_page.setStyleSheet("""
QWidget#chatPage, QStackedWidget#chatDisplay, QWidget#expandedOrbPage { background: #101119; }
QScrollArea#chatHistory { background: transparent; border: 0; }
QScrollArea#chatHistory QWidget#chatViewport, QWidget#chatContent, QWidget#readingColumn, QWidget#messageRow { background: #101119; }
QScrollArea#chatHistory QScrollBar:vertical { background: #101119; width: 12px; margin: 3px 1px; }
QScrollArea#chatHistory QScrollBar::handle:vertical { background: #858895; border-radius: 5px; min-height: 36px; }
QScrollArea#chatHistory QScrollBar::handle:vertical:hover { background: #b3afcc; }
QScrollArea#chatHistory QScrollBar::add-page:vertical, QScrollArea#chatHistory QScrollBar::sub-page:vertical { background: transparent; }
QScrollArea#chatHistory QScrollBar::add-line:vertical, QScrollArea#chatHistory QScrollBar::sub-line:vertical { height: 0; }
QWidget#userMessage, QFrame#userMessage { background: #272a3f; border: 1px solid #3e4360; border-radius: 17px; }
QWidget#assistantMessage, QFrame#assistantMessage { background: transparent; border: 0; }
QLabel#assistantMessageMark { background: #292633; border: 1px solid #403a50; border-radius: 14px; color: #c8b8ff; font-size: 15px; font-weight: 600; }
QLabel#messageMarkdown, QTextBrowser#messageMarkdown { background: transparent; border: 0; padding: 0; color: #eeeeF2; font-size: 16px; placeholder-text-color: #9a9fb7; selection-background-color: #514873; }
QTextBrowser#messageMarkdown p { margin: 4px 0; }
QTextBrowser#messageMarkdown pre, QPlainTextEdit#messageCode { background: #111215; border: 1px solid #32343b; border-radius: 10px; color: #e7e7ec; padding: 9px; font-family: Consolas, 'Cascadia Code', monospace; font-size: 13px; }
QPushButton#copyMessage { background: transparent; border: 0; border-radius: 7px; padding: 3px 7px; color: #989aa4; min-height: 20px; }
QPushButton#copyMessage:hover { background: #25262b; color: #f0f0f4; }
QPushButton#jumpToLatest { background: #292a31; border: 1px solid #42434b; border-radius: 14px; padding: 6px 14px; color: #eeeeF2; }
QPushButton#jumpToLatest:hover { background: #35363e; }
""")
        chat_layout = QVBoxLayout(self.chat_page)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.setSpacing(0)
        self.chat_display = QStackedWidget(self.chat_page)
        self.chat_display.setObjectName("chatDisplay")
        self.chat_display.addWidget(self.chat_scroll)
        self.jump_to_latest = QPushButton("Jump to latest")
        self.jump_to_latest.setObjectName("jumpToLatest")
        self.jump_to_latest.setFixedWidth(144)
        self.jump_to_latest.clicked.connect(self.scroll_to_bottom)
        self.jump_to_latest.hide()
        self.chat_display.currentChanged.connect(self._update_jump_button)
        self.expanded_orb_page = QWidget(self.chat_page)
        self.expanded_orb_page.setObjectName("expandedOrbPage")
        self.expanded_orb_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.expanded_orb_page.setStyleSheet(
            "QWidget#expandedOrbPage { background: transparent; }"
        )
        self.expanded_orb_layout = QVBoxLayout(self.expanded_orb_page)
        self.expanded_orb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chat_display.addWidget(self.expanded_orb_page)
        chat_layout.addWidget(self.chat_display, 1)
        chat_layout.addWidget(self.jump_to_latest, alignment=Qt.AlignmentFlag.AlignHCenter)
        home_scroll = QScrollArea()
        home_scroll.setWidgetResizable(True)
        home_scroll.setFrameShape(QFrame.Shape.NoFrame)
        home_scroll.setWidget(home)
        self.body.addWidget(home_scroll)
        self.action_grid = actions
        self.body.addWidget(self.chat_page)
        self.body.currentChanged.connect(self._place_orb)
        self._place_orb(self.body.currentIndex())
        content.addWidget(self.body, 1)
        self.transcript.textChanged.connect(self._load_compat_history)
        composer_frame = QFrame()
        composer_frame.setObjectName("messageComposer")
        composer_frame.setStyleSheet("""
QFrame#messageComposer { background: #1b1e2b; border: 1px solid #434761; border-radius: 18px; }
QPushButton#composerIcon { background: #272a3f; border: 0; border-radius: 11px; color: #e5e1f3; padding: 0; min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px; font-size: 21px; }
QPushButton#composerIcon:hover { background: #2b2c32; color: #f2f1f6; }
QPlainTextEdit#conversationInput { background: transparent; border: 0; border-radius: 8px; padding: 7px 5px; color: #f1f1f4; font-size: 16px; selection-background-color: #514873; }
QPushButton#dictateButton, QPushButton#voiceButton, QPushButton#microphoneButton, QPushButton#interruptButton, QPushButton#panelToggle { background: #25283a; border: 1px solid #40465d; border-radius: 9px; padding: 3px 7px; color: #dedee6; min-height: 28px; }
QPushButton#dictateButton:hover, QPushButton#voiceButton:hover, QPushButton#microphoneButton:hover, QPushButton#interruptButton:hover, QPushButton#panelToggle:hover { background: #2b2c32; color: #f2f1f6; }
QPushButton#interruptButton:disabled { color: #9799a5; background: #202126; }
QPushButton#microphoneButton:checked { background: #263b35; color: #baf1d8; }
QPushButton#sendButton { background: #a996ff; border: 0; border-radius: 13px; padding: 0; min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px; }
QPushButton#sendButton:hover { background: #b7a9ff; }
QPushButton#sendButton:disabled { background: #45424f; }
QPushButton#pastedTextCard { background: #25252b; border: 1px solid #393943; border-radius: 9px; color: #dad9e0; padding: 6px 10px; text-align: left; font-size: 11px; }
QPushButton#pastedTextCard:hover { background: #302e38; border-color: #5b536f; }
QLabel#imageAttachment { background: #25252b; border: 1px solid #393943; border-radius: 9px; color: #dedce5; padding: 7px 10px; }
""")
        composer = QVBoxLayout(composer_frame)
        composer.setContentsMargins(10, 9, 10, 8)
        composer.setSpacing(5)
        self.attach = QPushButton("+")
        self.attach.setObjectName("composerIcon")
        self.attach.setAccessibleName("Attach image")
        self.attach.setToolTip("Attach or remove an image")
        self.attach.setText("+")
        self.dictate.setObjectName("dictateButton")
        self.microphone.setText("Mic off")
        self.end_voice.setObjectName("voiceButton")
        self.stop.setObjectName("interruptButton")
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(8)
        input_row.addWidget(self.text_input, 1)
        composer.addLayout(input_row)
        keyboard = QPushButton()
        keyboard.setIcon(_dashboard_icon("M2 5h20v14H2z M5 9h2 M9 9h2 M13 9h2 M17 9h2 M6 14h12"))
        keyboard.setAccessibleName("Focus message field")
        keyboard.clicked.connect(self.text_input.setFocus)
        keyboard.hide()
        panel = QPushButton()
        panel.setIcon(_dashboard_icon("M3 3h18v18H3z M14 3v18"))
        panel.setAccessibleName("Toggle conversation panel")
        panel.setToolTip("Switch between home and chat")
        self.body.currentChanged.connect(lambda index: panel.setText("Home" if index else "Chat"))
        panel.setText("Home" if self.body.currentIndex() else "Chat")
        self.stop.setText("Stop")
        self.dictate.setToolTip("Transcribe speech into the message field")
        panel.setObjectName("panelToggle")
        panel.clicked.connect(lambda: self.body.setCurrentIndex(1 - self.body.currentIndex()))
        toolbar = QGridLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)
        self._toolbar = toolbar
        self._toolbar_buttons = (self.attach, self.dictate, self.microphone, self.end_voice,
                                 self.stop, panel, self.send)
        self._layout_toolbar()
        composer.addLayout(toolbar)
        composer_row = QHBoxLayout()
        composer_row.addStretch(1)
        composer_frame.setMaximumWidth(860)
        composer_row.addWidget(composer_frame, 100)
        composer_row.addStretch(1)
        self.image_attachment = QLabel()
        self.image_attachment.setObjectName("imageAttachment")
        self.image_attachment.setTextFormat(Qt.TextFormat.PlainText)
        self.image_attachment.setWordWrap(True)
        self.image_attachment.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.image_attachment.hide()
        composer.insertWidget(0, self.image_attachment)
        self.pasted_text_frame = QScrollArea()
        self.pasted_text_frame.setFrameShape(QFrame.Shape.NoFrame)
        self.pasted_text_frame.setWidgetResizable(True)
        self.pasted_text_frame.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pasted_text_frame.setObjectName("pastedTextScroll")
        self.pasted_text_frame.setStyleSheet(
            "QScrollArea#pastedTextScroll, QWidget#pastedCards { background: transparent; }"
        )
        pasted_cards = QWidget()
        pasted_cards.setObjectName("pastedCards")
        self.pasted_text_layout = QVBoxLayout(pasted_cards)
        self.pasted_text_layout.setContentsMargins(0, 0, 0, 0)
        self.pasted_text_layout.setSpacing(4)
        self.pasted_text_frame.setWidget(pasted_cards)
        self.text_input.pastedTextChanged.connect(self._refresh_pasted_text_cards)
        self.pasted_text_frame.hide()
        composer.insertWidget(1, self.pasted_text_frame)
        self.orb_slot = QWidget()
        self.orb_slot.setStyleSheet("background: transparent;")
        self.orb_slot.setFixedSize(100, 96)
        composer_row.addWidget(self.orb_slot)
        self.orb_slot.setVisible(self.body.currentIndex() == 1)
        self.body.currentChanged.connect(lambda index: self.orb_slot.setVisible(index == 1))
        self.body.currentChanged.connect(self._layout_toolbar)
        content.addLayout(composer_row)
        root.addWidget(main, 1)


    def _layout_toolbar(self, *_):
        # Leave room for the longer "Stop dictation" label during recording.
        compact = self.width() < (700 if self.body.currentIndex() else 590)
        if getattr(self, "_compact_toolbar", None) == compact:
            return
        self._compact_toolbar = compact
        for button in self._toolbar_buttons:
            self._toolbar.removeWidget(button)
        for column in range(8):
            self._toolbar.setColumnStretch(column, 0)
        if compact:
            for index, button in enumerate(self._toolbar_buttons[:4]):
                self._toolbar.addWidget(button, 0, index)
            self._toolbar.addWidget(self.stop, 1, 0, 1, 2)
            self._toolbar.addWidget(self._toolbar_buttons[5], 1, 2)
            self._toolbar.addWidget(self.send, 1, 3, Qt.AlignmentFlag.AlignRight)
        else:
            for index, button in enumerate(self._toolbar_buttons):
                self._toolbar.addWidget(button, 0, index if index < 5 else index + 1)
            self._toolbar.setColumnStretch(5, 1)

    def _update_chat_status(self, text):
        self.chat_status.setText(text)
        self.chat_status.setVisible(bool(text and text != "Ready") and self.body.currentIndex() == 1)

    def _refresh_pasted_text_cards(self):
        while self.pasted_text_layout.count():
            item = self.pasted_text_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        for index, text in enumerate(self.text_input._pasted_texts):
            preview = " ".join(text.split())[:20].replace("&", "&&")
            button = QPushButton(f"Pasted text · {len(text):,} chars   {preview}…   ×")
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setObjectName("pastedTextCard")
            button.setToolTip("Remove this pasted text")
            button.setAccessibleName(f"Remove pasted text {index + 1}, {len(text)} characters")
            button.clicked.connect(lambda checked=False, i=index: self.text_input.remove_pasted_text(i))
            self.pasted_text_layout.addWidget(button)
        self.pasted_text_layout.addStretch(1)
        if self.text_input._pasted_texts:
            rows = min(2, len(self.text_input._pasted_texts))
            card = self.pasted_text_layout.itemAt(0).widget()
            card.ensurePolished()
            self.pasted_text_frame.setFixedHeight(
                rows * card.sizeHint().height() + (rows - 1) * self.pasted_text_layout.spacing()
            )
        self.pasted_text_frame.setVisible(bool(self.text_input._pasted_texts))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_toolbar"):
            self._layout_toolbar()
        if hasattr(self, "action_grid"):
            self.home_subtitle.setVisible(self.height() >= 610)
            large = self.height() >= 720 and self.width() >= 855
            if large != getattr(self, "_large_actions", None):
                self._large_actions = large
                for button, _ in self.quick_actions.values():
                    button.set_large(large)
            columns = 3 if self.width() >= 540 else 2 if self.width() >= 420 else 1
            if columns != getattr(self, "_action_columns", None):
                self._action_columns = columns
                for index, (button, _) in enumerate(self.quick_actions.values()):
                    self.action_grid.removeWidget(button)
                    self.action_grid.addWidget(button, index // columns, index % columns)
            self._size_orb()
            if hasattr(self, "orb_slot") and self._workspace_active:
                self._orb_position_timer.start(0)

    def _size_orb(self):
        if self._orb_expanded:
            available = self.chat_display.height() or self.height() - 150
            diameter = min(300, max(200, int(min(self.width() * 0.36, available * 0.54))))
            self.core.setFixedSize(diameter, diameter)
            return
        if self._workspace_active and self.body.currentIndex() == 0:
            compact = self.height() < 700
            diameter = 88 if self.height() < 610 else 104 if compact else 138
        elif self.floating_assistant._mode == "workspace":
            diameter = 84
        elif self.floating_assistant._desktop_mode == "controls":
            diameter = 48
        else:
            diameter = 56
        self.core.setFixedSize(diameter, diameter)
        if self.core.parentWidget() is self.floating_assistant and self.floating_assistant._mode == "workspace":
            self.floating_assistant.adjustSize()

    def _show_floating_orb(self):
        if self._closing:
            return
        if not self.floating_assistant.isAncestorOf(self.core):
            current_parent = self.core.parentWidget()
            if current_parent is self.home_orb_layout.parentWidget():
                self.home_orb_layout.removeWidget(self.core)
            elif current_parent is not None and current_parent.layout() is not None:
                current_parent.layout().removeWidget(self.core)
            self.core.setParent(self.floating_assistant)
            self.floating_assistant.layout().addWidget(self.core)
            self._orb_expanded = False
        self.core.draggable = True
        self.core.setCursor(Qt.CursorShape.OpenHandCursor)
        self.core.setToolTip("Drag anywhere on screen · Click to switch bar · Double-click to type")
        self.floating_assistant.set_desktop_mode(self.floating_assistant._desktop_mode)
        self._size_orb()
        self.floating_assistant.place_near(self._desktop_panel_position)
        self.floating_assistant.show()
        self.floating_assistant.raise_()

    def _show_workspace_orb(self):
        if self.window().isVisible() and not self.isVisible():
            self.floating_assistant.hide()
            return
        if self.body.currentIndex() == 0:
            return_focus = self.floating_assistant.isActiveWindow()
            self.floating_assistant.hide()
            if return_focus and self.window().isVisible():
                self.window().activateWindow()
            if self.core.parentWidget() is not self.home_orb_layout.parentWidget():
                current_parent = self.core.parentWidget()
                if current_parent is not None and current_parent.layout() is not None:
                    current_parent.layout().removeWidget(self.core)
                self.core.setParent(self.home_orb_layout.parentWidget())
                self._size_orb()
                self.home_orb_layout.insertWidget(
                    0, self.core, alignment=Qt.AlignmentFlag.AlignHCenter
                )
            else:
                self._size_orb()
            self.core.draggable = False
            self.core.unsetCursor()
            self.core.setToolTip("Virgo is ready")
            self.core.show()
            self.home_orb_layout.invalidate()
            if self.home_orb_layout.parentWidget() is not None:
                self.home_orb_layout.parentWidget().updateGeometry()
            return

        if not self.floating_assistant.isAncestorOf(self.core):
            current_parent = self.core.parentWidget()
            if current_parent is self.home_orb_layout.parentWidget():
                self.home_orb_layout.removeWidget(self.core)
            elif current_parent is not None and current_parent.layout() is not None:
                current_parent.layout().removeWidget(self.core)
            self.core.setParent(self.floating_assistant)
            self.floating_assistant.layout().addWidget(self.core)
        self.core.draggable = False
        self.core.unsetCursor()
        self.floating_assistant.set_workspace_orb_mode()
        self.floating_assistant.place_near(self._orb_anchor())
        self._orb_position_timer.start(0)
        self.floating_assistant.show()
        self.floating_assistant.raise_()

    def _set_workspace_active(self, active: bool):
        if self._closing:
            return
        self._workspace_active = bool(active)
        if self._workspace_active:
            self._show_workspace_orb()
        else:
            self._show_floating_orb()

    def _sync_workspace_active_from_focus(self, active_window=None):
        owner = self.window()
        if active_window is None:
            active_window = QApplication.activeWindow()
        panel_is_workspace_window = self.floating_assistant._mode == "workspace" and (
            self.floating_assistant.isActiveWindow()
            or active_window is self.floating_assistant
            or (
                active_window is not None
                and active_window.window() is self.floating_assistant
            )
        )
        self._set_workspace_active(owner.isActiveWindow() or panel_is_workspace_window)

    def _focus_active_composer(self):
        if self._workspace_active:
            self.body.setCurrentIndex(1)
            self.text_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        else:
            self.floating_assistant.focus_input()

    def _handle_orb_click(self):
        if self._workspace_active:
            self.body.setCurrentIndex(1)
            self.text_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        else:
            self.floating_assistant.toggle_desktop_mode()

    def _orb_anchor(self):
        if self._workspace_orb_position is not None:
            return self._workspace_orb_position
        return self.orb_slot.mapToGlobal(QPoint(2, 0))

    def showEvent(self, event):
        super().showEvent(event)
        self._set_workspace_active(True)
        self._position_floating_orb()

    def hideEvent(self, event):
        if self._workspace_active and not self._closing and self.window().isVisible():
            return_focus = self.floating_assistant.isActiveWindow()
            self.floating_assistant.hide()
            if return_focus:
                self.window().activateWindow()
        super().hideEvent(event)

    def _position_floating_orb(self):
        if self._closing or not self.floating_assistant.isWindow():
            return
        owner = self.window()
        if owner.isVisible() and not self.isVisible():
            return
        if owner is not self._floating_owner:
            if self._floating_owner is not None:
                self._floating_owner.removeEventFilter(self._floating_lifecycle_filter)
            owner.installEventFilter(self._floating_lifecycle_filter)
            self.floating_assistant.installEventFilter(self._floating_lifecycle_filter)
            self._floating_owner = owner
        if self._workspace_active and self.body.currentIndex() == 1:
            self.floating_assistant.place_near(self._orb_anchor())
        elif not self._workspace_active:
            self.floating_assistant.place_near(self._desktop_panel_position)

    def _remember_orb_position(self, position):
        if self._workspace_active:
            self._workspace_orb_position = position
        else:
            self._desktop_panel_position = position

    def toggle_orb_fullscreen(self) -> None:
        self._focus_active_composer()

    def _show_chat(self) -> None:
        self.body.setCurrentIndex(1)

    def _place_orb(self, page_index: int) -> None:
        del page_index
        if self._workspace_active:
            self._show_workspace_orb()
        else:
            self._show_floating_orb()

    def _add_message_bubble(self, role: str, text: str) -> _MessageBubble:
        scroll = self.chat_scroll.verticalScrollBar()
        self._chat_scroll_anchor = scroll.value()
        self._chat_auto_follow = scroll.value() >= scroll.maximum() - 3
        if self.chat_message_layout.count():
            self.chat_message_layout.takeAt(self.chat_message_layout.count() - 1)
        bubble = _MessageBubble(role, text)
        self.chat_message_layout.addWidget(_MessageRow(bubble))
        self.chat_message_layout.addStretch(1)
        self._message_bubbles.append(bubble)
        self._show_chat()
        return bubble

    def _copy_chat(self) -> None:
        messages = [*self._earlier_messages, *((b.role, b.text) for b in self._message_bubbles)]
        QApplication.clipboard().setText("\n\n".join(f"{role}:\n{text}" for role, text in messages))

    def _clear_message_bubbles(self) -> None:
        self._selection.dragging = False
        self._selection.timer.stop()
        self._selection.clear()
        self._earlier_messages.clear()
        self._earlier_button = None
        self._live_bubbles.clear()
        self._message_bubbles.clear()
        while self.chat_message_layout.count():
            item = self.chat_message_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.chat_message_layout.addStretch(1)
        self._chat_scroll_anchor = 0
        self._chat_auto_follow = True
        self._adjusting_chat_scroll = True
        self.chat_scroll.verticalScrollBar().setValue(0)
        self._adjusting_chat_scroll = False
        self._update_jump_button()

    def _load_compat_history(self) -> None:
        if self._writing_transcript:
            return
        history = self.transcript.toPlainText().strip()
        self._clear_message_bubbles()
        self._streaming_assistant = False
        self._streaming_bubble = None
        self._streaming_text = ""
        if not history:
            self.body.setCurrentIndex(0)
            return
        messages = []
        for part in re.split(r"\n\n(?=(?:User|Virgo):\n)", history):
            match = re.match(r"^(User|Virgo):\n(.*)$", part, re.S)
            if match:
                messages.append((match.group(1), match.group(2).rstrip()))
        # Keep the whole transcript for copy/export. Build rich Qt documents
        # only for the latest page until the user asks to read further back.
        self._earlier_messages = messages[:-30]
        if self._earlier_messages:
            self._earlier_button = QPushButton("Load earlier messages")
            self._earlier_button.clicked.connect(self._load_earlier_messages)
            self.chat_message_layout.insertWidget(0, self._earlier_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        for role, text in messages[-30:]:
            self._add_message_bubble(role, text)
        if not self._message_bubbles:
            self.body.setCurrentIndex(0)
        else:
            self.scroll_to_bottom()

    def _load_earlier_messages(self) -> None:
        if not self._earlier_messages:
            return
        page = self._earlier_messages[-30:]
        del self._earlier_messages[-30:]
        self._chat_auto_follow = False
        self._chat_scroll_anchor = 0
        bubbles = [_MessageBubble(role, text) for role, text in page]
        for index, bubble in enumerate(bubbles, 1):
            self.chat_message_layout.insertWidget(index, _MessageRow(bubble))
        self._message_bubbles[:0] = bubbles
        if not self._earlier_messages:
            self._earlier_button.hide()
            self._earlier_button.deleteLater()
            self._earlier_button = None
        self.chat_scroll.verticalScrollBar().setValue(0)
        self._update_jump_button()

    def scroll_to_bottom(self) -> None:
        scroll = self.chat_scroll.verticalScrollBar()
        self._chat_auto_follow = True
        self._adjusting_chat_scroll = True
        scroll.setValue(scroll.maximum())
        self._adjusting_chat_scroll = False
        self.jump_to_latest.hide()
        self._orb_position_timer.start(0)

    def _chat_scroll_range_changed(self, _minimum: int, maximum: int) -> None:
        scroll = self.chat_scroll.verticalScrollBar()
        self._adjusting_chat_scroll = True
        scroll.setValue(maximum if self._chat_auto_follow else self._chat_scroll_anchor)
        self._adjusting_chat_scroll = False

    def _chat_scroll_value_changed(self, value: int) -> None:
        if self._adjusting_chat_scroll:
            return
        scroll = self.chat_scroll.verticalScrollBar()
        self._chat_scroll_anchor = value
        self._chat_auto_follow = value >= scroll.maximum() - 3
        self._update_jump_button()

    def _update_jump_button(self, *_):
        self.jump_to_latest.setVisible(
            self.chat_display.currentIndex() == 0 and not self._chat_auto_follow
        )
        self._orb_position_timer.start(0)

    def _open_model_menu(self) -> None:
        button = self.model_label
        offset = QPoint(button.width() - self.model_menu.sizeHint().width(), button.height() + 5)
        self.model_menu.popup(button.mapToGlobal(offset))

    def set_model_choices(self, *, native: bool, gemini: bool) -> None:
        self.native_model_action.setEnabled(native)
        self.native_model_action.setText("Virgo Native" if native else "Virgo Native (unavailable)")
        self.gemini_model_action.setEnabled(gemini)
        self.gemini_model_action.setText("Gemini" if gemini else "Gemini (API key required)")

    def set_active_model(self, model: str | None) -> None:
        name = model or "Select model"
        native = name == "virgo-slm-native-v1"
        gemini = name.startswith("gemini-")
        self.native_model_action.setChecked(native)
        self.gemini_model_action.setChecked(gemini)
        self.model_label.setText(
            "Virgo Native" if native else "Gemini" if gemini else
            "Virgo SLM" if name.startswith("virgo-slm-") else name
        )
        self.model_label.setToolTip(f"Switch chat model · {name}")

    def set_model_readiness(self, models: Iterable[str]) -> None:
        values = tuple(models)
        self.current_action.setText("Models available: " + ", ".join(values) if values else "Select a model to chat.")

    def set_voice_state(self, state_name: str) -> None:
        if state_name == "listening" and not self.microphone.isChecked():
            state_name = "idle"
        label = {"idle": "Ready", "listening": "Listening...", "processing_speech": "Understanding...",
                 "thinking": "Thinking...", "speaking": "Speaking...", "working": "Working...",
                 "error": "Needs attention", "offline": "Offline"}.get(
                     state_name, state_name.replace("_", " ").title())
        self.voice_state.setText(label)
        self.core.set_state(state_name)

    def present_state(self, state_name: str, message: str) -> None:
        self.set_voice_state(state_name)
        self.current_action.setText(message)
        self.focus_card.set_values(label=message)
        self.activity.present_state(state_name, message)
        if state_name == "working" and self.floating_assistant._busy:
            self.floating_assistant.set_activity_status(message or "Running command", True)

    def update_live_message(self, role, text, completed=None):
        if not text.strip():
            return
        bubble = self._live_bubbles.get(role)
        if bubble is None:
            bubble = self._add_message_bubble(role, text)
            self._live_bubbles[role] = bubble
        bubble.set_message(text, streaming=completed is None)
        if completed is None:
            return
        self._live_bubbles.pop(role)
        if not completed:
            badge = QLabel("Speech paused" if role == "User" else "Reply stopped")
            badge.setStyleSheet("color: #b4aec7; font-size: 11px; background: transparent;")
            bubble.layout().addWidget(badge)
        if role == "Virgo":
            self.floating_assistant.show_reply(text)
        self._writing_transcript = True
        try:
            self.transcript.moveCursor(QTextCursor.MoveOperation.End)
            prefix = "" if self.transcript.document().isEmpty() else "\n\n"
            self.transcript.insertPlainText(f"{prefix}{role}:\n{text}")
        finally:
            self._writing_transcript = False

    def finish_live_messages(self):
        for role, bubble in tuple(self._live_bubbles.items()):
            self.update_live_message(role, bubble.text, False)

    def append_message(self, role: str, text: str) -> None:
        normalized_role = "User" if role.casefold() == "user" else "Virgo"
        if normalized_role == "Virgo":
            self.floating_assistant.show_reply(text)
        prefix = "" if self.transcript.document().isEmpty() else "\n\n"
        self._writing_transcript = True
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        self.transcript.insertPlainText(f"{prefix}{normalized_role}:\n{text}")
        self._writing_transcript = False
        self._add_message_bubble(normalized_role, text)
        self._streaming_assistant = False
        self._streaming_bubble = None
        self._streaming_text = ""

    def append_assistant_chunk(self, text: str) -> None:
        if not text:
            return
        if not self._streaming_assistant:
            prefix = "" if self.transcript.document().isEmpty() else "\n\n"
            self._writing_transcript = True
            self.transcript.moveCursor(QTextCursor.MoveOperation.End)
            self.transcript.insertPlainText(prefix + "Virgo:\n")
            self._writing_transcript = False
            self._streaming_assistant = True
            self._streaming_text = ""
            self._streaming_bubble = self._add_message_bubble("Virgo", "")
        self._streaming_text += text
        self.floating_assistant.show_reply(self._streaming_text)
        scroll = self.chat_scroll.verticalScrollBar()
        self._chat_scroll_anchor = scroll.value()
        self._chat_auto_follow = scroll.value() >= scroll.maximum() - 3
        self._writing_transcript = True
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        self.transcript.insertPlainText(text)
        self._writing_transcript = False
        assert self._streaming_bubble is not None
        self._streaming_bubble.set_message(self._streaming_text, streaming=True)

    def set_busy(self, busy: bool) -> None:
        if not busy and self._streaming_bubble is not None:
            self._streaming_bubble.set_message(self._streaming_text)
        self.text_input.setEnabled(not busy and self._can_chat)
        self.send.setEnabled(not busy and self._can_chat)
        if self._can_chat:
            self.floating_assistant.set_busy(busy)
        else:
            self.floating_assistant.set_chat_enabled(False)
        self.push_to_talk.setEnabled(not busy and self._can_ptt)
        self.voice_mode.setEnabled(not busy and self._can_voice)
        self.stop.setEnabled(busy)
        self.current_action.setText("Working on your request..." if busy else "Waiting for your command...")


class _VoiceOrbWidget(QFrame):
    """Paint a neon voice orb with a lightweight animated waveform."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("voiceOrb")
        self.setMinimumSize(280, 280)
        self._state = "idle"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(42)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.10) % (2 * 3.1415926535)
        self.update()

    def set_state(self, state_name: str) -> None:
        self._state = state_name
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        center = rect.center()
        size = min(rect.width(), rect.height())
        outer = size * 0.31
        inner = size * 0.25

        # Ambient rings
        for extra, alpha in ((0.17, 28), (0.11, 44), (0.06, 72)):
            pen = QPen(QColor(165, 73, 255, alpha), 2)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            radius = outer * (1 + extra)
            p.drawEllipse(center, int(radius), int(radius))

        glow = QRadialGradient(center, inner * 1.05)
        glow.setColorAt(0.0, QColor(255, 92, 232, 130))
        glow.setColorAt(0.42, QColor(117, 82, 255, 72))
        glow.setColorAt(1.0, QColor(17, 10, 42, 0))
        p.setBrush(glow)
        p.setPen(QPen(QColor(193, 99, 255, 210), 2))
        p.drawEllipse(center, int(outer), int(outer))

        core = QRadialGradient(center, inner)
        core.setColorAt(0.0, QColor(30, 12, 57, 240))
        core.setColorAt(0.7, QColor(12, 14, 34, 245))
        core.setColorAt(1.0, QColor(5, 8, 22, 245))
        p.setBrush(core)
        p.setPen(QPen(QColor(137, 80, 255, 220), 2))
        p.drawEllipse(center, int(inner), int(inner))

        # Waveform
        wave = QLinearGradient(rect.left(), 0, rect.right(), 0)
        wave.setColorAt(0.0, QColor(255, 91, 226, 170))
        wave.setColorAt(0.5, QColor(149, 79, 255, 255))
        wave.setColorAt(1.0, QColor(54, 133, 255, 220))
        pen = QPen(QBrush(wave), max(2, int(size * 0.009)))
        p.setPen(pen)
        path = QPainterPath()
        import math

        y0 = center.y()
        start_x = int(center.x() - inner * 0.82)
        end_x = int(center.x() + inner * 0.82)
        width = max(1, end_x - start_x)
        for i in range(81):
            x = start_x + width * i / 80
            t = i / 80 * math.pi * 2.8
            amplitude = inner * (0.045 + 0.032 * (1 + math.sin(self._phase)) / 2)
            y = y0 + math.sin(t + self._phase) * amplitude
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        p.drawPath(path)
        p.setBrush(QColor(255, 176, 255, 235))
        p.setPen(QPen(QColor(255, 232, 255, 230), 1))
        p.drawEllipse(center, max(4, int(size * 0.011)), max(4, int(size * 0.011)))
        p.end()


class _InfoCard(QFrame):
    def __init__(
        self, title: str, value: str, detail: str, *, accent: str, object_name: str
    ) -> None:
        super().__init__()
        self.setObjectName(object_name)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 11, 12, 11)
        title_label = QLabel(title)
        title_label.setObjectName("cardEyebrow")
        self.value = QLabel(value)
        self.value.setObjectName("cardValue")
        self.value.setStyleSheet(f"color: {accent};")
        detail_label = QLabel(detail)
        detail_label.setObjectName("cardDetail")
        detail_label.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(self.value)
        layout.addWidget(detail_label)

    def set_values(self, *, label: str | None = None, value: str | None = None) -> None:
        if label is not None:
            self.value.setText(label)
        if value is not None:
            self.value.setText(value)


class _ContextCard(_InfoCard):
    def __init__(self) -> None:
        super().__init__(
            "Context",
            "Session  •  Active",
            "You & Virgo  •  Connected\nMemory  •  Enabled\nVoice Mode  •  Ready",
            accent="#52e09b",
            object_name="contextCard",
        )


class _ShortcutCard(_InfoCard):
    def __init__(self) -> None:
        super().__init__(
            "Shortcuts",
            "Open VS Code  ›",
            "Research Anything  ›\nCreate Image  ›\nScreen Learning  ›",
            accent="#d9c7ff",
            object_name="shortcutsCard",
        )


class _TrustSafetyCard(_InfoCard):
    def __init__(self) -> None:
        super().__init__(
            "Trust & Safety",
            "✓  Verified",
            "Every action is documented.\nSanitized  •  Verified  •  Private",
            accent="#52e09b",
            object_name="trustSafetyCard",
        )


class _CapabilitiesCard(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("capabilitiesCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 11, 12, 11)
        title = QLabel("Capabilities")
        title.setObjectName("cardEyebrow")
        layout.addWidget(title)
        grid = QGridLayout()
        items = (
            ("Conversation", "Active", "#52e09b"),
            ("Voice & STT", "Active", "#52e09b"),
            ("TTS Speech", "Active", "#52e09b"),
            ("Image Gen", "Ready", "#9ea8bd"),
            ("Desktop Ctrl", "Not Configured", "#ffb05c"),
            ("Internet Res", "Not Configured", "#ffb05c"),
        )
        for index, (name, status, color) in enumerate(items):
            card = QFrame()
            card.setObjectName("capabilityTile")
            tile = QVBoxLayout(card)
            tile.setContentsMargins(8, 7, 8, 7)
            n = QLabel(name)
            n.setObjectName("tileName")
            s = QLabel(status)
            s.setStyleSheet(f"color: {color}; font-weight: 650;")
            tile.addWidget(n)
            tile.addWidget(s)
            grid.addWidget(card, index // 2, index % 2)
        layout.addLayout(grid)
        view_all = QLabel("View all capabilities  ›")
        view_all.setObjectName("viewAll")
        layout.addWidget(view_all)


class ProjectsView(_LabeledView):
    def __init__(self) -> None:
        super().__init__("Projects", "Keep related chats and instructions together.")
        self.name = QLineEdit()
        self.name.setPlaceholderText("New project name")
        self.create = QPushButton("Create project")
        create_row = QHBoxLayout()
        create_row.addWidget(self.name, 1)
        create_row.addWidget(self.create)
        self.projects = QListWidget()
        self.projects.setAccessibleName("Projects")
        self.chats = QListWidget()
        self.chats.setAccessibleName("Project chats")
        lists = QHBoxLayout()
        lists.addWidget(_panel("Projects", self.projects), 2)
        lists.addWidget(_panel("Chats in project", self.chats), 3)
        self.instructions = QTextEdit()
        self.instructions.setPlaceholderText("Project instructions for Virgo")
        self.instructions.setMaximumHeight(98)
        self.instructions.setAccessibleName("Project instructions")
        self.save_instructions = QPushButton("Save instructions")
        self.add_chat = QPushButton("Add current chat")
        self.remove_chat = QPushButton("Remove selected chat")
        buttons = QHBoxLayout()
        for button in (self.add_chat, self.remove_chat, self.save_instructions):
            buttons.addWidget(button)
        self.status = _label("Choose or create a project.", "muted")
        self.create.setObjectName("primary")
        self.save_instructions.setObjectName("primary")
        self.content_layout.addLayout(create_row)
        self.content_layout.addLayout(lists, 1)
        self.content_layout.addWidget(self.instructions)
        self.content_layout.addLayout(buttons)
        self.content_layout.addWidget(self.status)


class SessionsView(_LabeledView):
    def __init__(self) -> None:
        super().__init__("Conversations", "Search saved chats, preview messages and reopen a session.", "History")
        self.sessions = QListWidget()
        self.sessions.setAccessibleName("Session history")
        self.history = QTextEdit()
        self.history.setReadOnly(True)
        self.new_session = QPushButton("New session")
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search session titles and messages")
        self.query.setAccessibleName("Search sessions")
        self.title = QLineEdit()
        self.title.setPlaceholderText("Session title")
        self.rename = QPushButton("Rename")
        self.archive = QPushButton("Archive")
        self.restore = QPushButton("Restore")
        self.delete = QPushButton("Delete")
        self.show_archived = QCheckBox("Show archived")
        self.storage = _label("Storage usage unavailable", "muted")
        self.new_session.setObjectName("primary")
        self.delete.setObjectName("danger")
        self.history.setPlaceholderText("Select a conversation to preview its messages.")
        self.history.setAccessibleName("Selected conversation")
        search = QHBoxLayout()
        search.addWidget(self.query, stretch=1)
        search.addWidget(self.show_archived)
        self.content_layout.addLayout(search)
        row = QHBoxLayout()
        row.addWidget(_panel("Sessions", self.sessions), stretch=2)
        row.addWidget(_panel("Preview", self.history), stretch=3)
        self.content_layout.addLayout(row, stretch=1)
        controls = QGridLayout()
        controls.addWidget(self.title, 0, 0, 1, 2)
        controls.addWidget(self.rename, 0, 2)
        controls.addWidget(self.new_session, 0, 3)
        controls.addWidget(self.archive, 1, 0)
        controls.addWidget(self.restore, 1, 1)
        controls.addWidget(self.delete, 1, 2)
        controls.addWidget(self.storage, 1, 3)
        self.content_layout.addLayout(controls)

    def set_sessions(self, titles: Iterable[str]) -> None:
        self.sessions.clear()
        self.sessions.addItems(list(titles))


class HealthView(_LabeledView):
    COMPONENTS = (
        "STT",
        "Local LLM",
        "TTS",
        "Microphone",
        "Speaker",
        "Storage",
        "Rust core",
    )

    def __init__(self) -> None:
        super().__init__(
            "System health",
            "Check local models, audio devices and storage before starting a task.",
            "System",
        )
        self.results = QListWidget()
        self.results.setAccessibleName("Provider health results")
        self.check_summary = _label("", "muted")
        self.set_results((component, "Unknown") for component in self.COMPONENTS)
        self.refresh = QPushButton("Refresh checks")
        self.refresh.setObjectName("primary")
        self.content_layout.addWidget(_panel("Components", self.check_summary, self.results), stretch=1)
        self.content_layout.addWidget(self.refresh)

    def set_results(self, results: Iterable[tuple[str, str]]) -> None:
        self.results.clear()
        rows = list(results)
        self.results.addItems([f"{name}: {status}" for name, status in rows])
        unknown = sum(str(status).casefold() == "unknown" for _, status in rows)
        self.check_summary.setText(
            f"{len(rows)} components   ·   {unknown} awaiting a check" if unknown
            else f"{len(rows)} checks reported" if rows else "No results yet"
        )
        for index, (_, status) in enumerate(rows):
            ready = str(status).casefold().split(" ", 1)[0] in {"ready", "ok", "available", "healthy"}
            tint = "#83dbbd" if ready else "#b4b6d1" if str(status).casefold() == "unknown" else "#ebc888"
            self.results.item(index).setIcon(_dashboard_icon("M4 12l5 5L20 6" if ready else "M12 6v6 M12 17v1 M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20", tint))


class SettingsView(_LabeledView):
    def __init__(self) -> None:
        super().__init__(
            "Settings",
            "Choose how Virgo talks, listens and handles your data.",
            "Preferences",
        )
        form = _form()
        self.user_mode = QComboBox()
        self.user_mode.addItems(("Beginner", "Advanced"))
        self.user_mode.setToolTip("Changes the amount of technical detail shown; security permissions stay the same.")
        preference = QSettings("Virgo AI", "Desktop")
        self.user_mode.setCurrentText(preference.value("interface_detail", "Beginner"))
        self.user_mode.currentTextChanged.connect(lambda value: preference.setValue("interface_detail", value))
        form.addRow("Interface detail", self.user_mode)
        self.reduced_motion = QCheckBox("Reduce animation and motion")
        self.reduced_motion.setToolTip("Use the orb's still image and reduce motion while preserving voice state.")
        form.addRow("Motion", self.reduced_motion)
        self.content_layout.addWidget(_panel("Interface", form, _label(
            "Advanced mode shows more technical detail. Permission checks stay the same.", "muted"
        )))
        form = _form()
        self.model = QComboBox()
        self.pipeline = QComboBox()
        self.pipeline.addItems(["Standard", "Gemini Live"])
        self.microphone = QComboBox()
        self.speaker = QComboBox()
        self.voice = QComboBox()
        self.voice_status = QLabel("Voice profile not loaded")
        self.voice_status.setWordWrap(True)
        self.custom_voice_status = _label("Voice cloning is not configured.", "muted")
        form.addRow("Local model", self.model)
        form.addRow("Voice pipeline", self.pipeline)
        form.addRow("Microphone", self.microphone)
        self.recognition_language = QComboBox()
        self.recognition_language.addItem("Auto detect", "auto")
        self.recognition_language.addItem("Hindi / Hinglish", "hi")
        self.recognition_language.addItem("English", "en")
        self.recognition_language.setToolTip(
            "Applies to dictation and Standard voice. Gemini Live detects its own language."
        )
        language = os.getenv("VIRGO_STT_LANGUAGE") or preference.value("stt_language", "auto")
        self.recognition_language.setCurrentIndex(
            max(0, self.recognition_language.findData(str(language).lower().strip()))
        )
        self.recognition_language.currentIndexChanged.connect(
            lambda _: preference.setValue("stt_language", self.recognition_language.currentData())
        )
        form.addRow("Local speech language", self.recognition_language)
        form.addRow("Speaker", self.speaker)
        form.addRow("Voice", self.voice)
        form.addRow("Voice identity", self.voice_status)
        form.addRow("Custom voice", self.custom_voice_status)
        self.content_layout.addWidget(_panel("Model and voice", form))
        form = _form()
        self.identify_speakers = QCheckBox("Identify speakers in dictation")
        self.identify_speakers.setChecked(preference.value("identify_speakers", True, type=bool))
        self.identify_speakers.toggled.connect(
            lambda enabled: preference.setValue("identify_speakers", enabled)
        )
        self.identify_speakers.setToolTip("Tentative local voice matching; not an authentication method")
        self.forget_speaker = QPushButton("Remove saved speaker profile")
        form.addRow("Speaker identification", self.identify_speakers)
        self.forget_speaker.setObjectName("danger")
        form.addRow("Speaker profiles", self.forget_speaker)
        self.content_layout.addWidget(_panel("Speaker profiles", form))
        form = _form()
        self.owner_login_status = QLabel("Email login status unknown")
        self.owner_login_status.setWordWrap(True)
        form.addRow("Email login", self.owner_login_status)
        self.remote_activity_login = QPushButton("Sign in / switch activity account")
        form.addRow("Activity account", self.remote_activity_login)
        self.share_activity = QCheckBox(
            "Share my chat and task messages with the workspace owner"
        )
        self.share_activity.setToolTip(
            "Off by default. When enabled, each completed message pair is uploaded over HTTPS for review."
        )
        self.content_layout.addWidget(_panel(
            "Account and privacy", form, self.share_activity,
            _label("Sharing sends new messages and task responses to the workspace owner for review.", "muted")
        ))
        self.content_layout.addStretch()
        for combo in self.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_options(
        self,
        *,
        models: Iterable[str] = (),
        microphones: Iterable[str] = (),
        speakers: Iterable[str] = (),
        voices: Iterable[str] = (),
    ) -> None:
        for combo, values in (
            (self.model, models),
            (self.microphone, microphones),
            (self.speaker, speakers),
            (self.voice, voices),
        ):
            combo.clear()
            combo.addItems(list(values))


class PermissionsView(_LabeledView):
    def __init__(self) -> None:
        super().__init__(
            "Permissions",
            "Check the controls for devices, providers and changes to your system.",
            "Privacy",
        )
        self.summary = QListWidget()
        self.summary.addItems(
            (
                "Microphone: user controlled",
                "Speaker: user controlled",
                "Cloud providers: disabled without consent",
                "Dangerous actions: explicit permission required",
            )
        )
        self.summary.setAccessibleName("Permission boundaries")
        self.summary.setWordWrap(True)
        self.content_layout.addWidget(_panel("Access rules", self.summary), stretch=1)


class DiagnosticsView(_LabeledView):
    def __init__(self) -> None:
        super().__init__(
            "Logs and diagnostics",
            "Review the local system snapshot. Conversations and raw audio stay out of this view.",
            "System",
        )
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("No diagnostic snapshot collected")
        self.refresh = QPushButton("Refresh diagnostics")
        self.refresh.setObjectName("primary")
        self.output.setObjectName("codeOutput")
        self.output.setAccessibleName("Local diagnostic snapshot")
        self.content_layout.addWidget(_panel("Latest snapshot", self.output), stretch=1)
        self.content_layout.addWidget(self.refresh)

    def set_summary(self, summary: str) -> None:
        self.output.setPlainText(summary)


class CreationView(_LabeledView):
    """Functional controlled-creation workspace without presentation logic."""

    def __init__(self) -> None:
        super().__init__(
            "Code and build",
            "Inspect the plan and preview before approving a change.",
            "Tools",
        )
        self.content_layout.addWidget(
            WorkflowStepper(
                (
                    "Request",
                    "Analyze",
                    "Plan",
                    "Preview",
                    "Approve",
                    "Apply",
                    "Validate",
                    "Accept / Rollback",
                )
            )
        )
        form = _form()
        self.workspace = QLineEdit()
        self.workspace.setPlaceholderText("Absolute local workspace path")
        self.request = QTextEdit()
        self.request.setPlaceholderText("Describe the local file creation or edit")
        self.request.setMaximumHeight(80)
        form.addRow("Workspace", self.workspace)
        form.addRow("Request", self.request)
        self.analyze = QPushButton("Analyze and plan")
        self.capability = QLabel("Capability: Not detected")
        self.provider = QLabel("Provider/model: Not selected")
        self.specification = QTextEdit()
        self.specification.setReadOnly(True)
        self.specification.setMaximumHeight(100)
        self.plan = QListWidget()
        self.plan.setAccessibleName("Creation plan")
        self.files = QListWidget()
        self.files.setAccessibleName("Proposed files")
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("No preview prepared")
        self.approval_summary = QLabel("No mutation approved")
        self.approval_summary.setWordWrap(True)
        self.approve = QPushButton("Approve exact preview")
        self.apply = QPushButton("Apply approved changes")
        self.accept = QPushButton("Accept changes")
        self.rollback = QPushButton("Rollback changes")
        self.task_status = QLabel("Task status: IDLE")
        self.validation_status = QLabel("Validation/Test: Not run")
        for button in (self.approve, self.apply, self.accept, self.rollback):
            button.setEnabled(False)
        controls = QGridLayout()
        for index, button in enumerate((self.approve, self.apply, self.accept, self.rollback)):
            controls.addWidget(button, index // 2, index % 2)
        self.analyze.setObjectName("primary")
        self.rollback.setObjectName("danger")
        self.preview.setObjectName("codeOutput")
        self.specification.setPlaceholderText("The analysis will appear here.")
        for info in (self.capability, self.provider, self.task_status, self.validation_status):
            info.setObjectName("muted")
            info.setWordWrap(True)
        self.content_layout.addWidget(_panel("New request", form, self.analyze, self.capability, self.provider))
        self.content_layout.addWidget(_panel("Specification", self.specification))
        lists = QHBoxLayout()
        lists.addWidget(_panel("Plan", self.plan))
        lists.addWidget(_panel("Proposed files", self.files))
        self.content_layout.addLayout(lists)
        self.content_layout.addWidget(_panel("Preview changes", self.preview, self.approval_summary,
                                             controls, self.validation_status, self.task_status))

    def set_busy(self, busy: bool) -> None:
        self.analyze.setEnabled(not busy)
        if busy:
            for button in (self.approve, self.apply, self.accept, self.rollback):
                button.setEnabled(False)

    def set_status(self, status: str) -> None:
        self.task_status.setText(f"Task status: {status.upper()}")


class SecurityView(_LabeledView):
    """Read-only, explicitly scoped Stage 3 security workspace."""

    def __init__(self) -> None:
        super().__init__(
            "Security workspace",
            "Only review projects you own or have permission to assess. Network checks require separate approval.",
            "Tools",
        )
        self.content_layout.addWidget(
            WorkflowStepper(
                (
                    "Authorize",
                    "Configure",
                    "Analyze",
                    "Findings",
                    "Recommendation",
                    "Remediate",
                    "Verify / Rollback",
                )
            )
        )
        form = _form()
        self.workspace = QLineEdit()
        self.workspace.setPlaceholderText("Absolute authorized workspace path")
        self.ownership = QCheckBox(
            "I have permission to assess this project"
        )
        self.ownership.setToolTip("Confirms authorization for this local project assessment. It does not enable broad network scanning.")
        self.objective = QComboBox()
        self.objective.addItems(
            (
                "Secure code review",
                "Configuration audit",
                "Dependency assessment",
                "Log analysis",
                "Lab security assessment",
            )
        )
        self.scope = QLabel("Scope: local project / read-only / network disabled")
        self.scope.setWordWrap(True)
        self.analysis_type = QComboBox()
        self.analysis_type.addItems(("Project assessment", "Project + selected logs"))
        self.selected_logs = QLineEdit()
        self.selected_logs.setPlaceholderText(
            "Optional comma-separated relative .log paths"
        )
        self.selected_checks = QLabel(
            "Checks: code, secrets, configuration, dependencies, selected logs"
        )
        self.selected_checks.setWordWrap(True)
        form.addRow("Authorized workspace", self.workspace)
        form.addRow("Authorization", self.ownership)
        form.addRow("Defensive objective", self.objective)
        form.addRow("Assessment", self.analysis_type)
        form.addRow("Selected logs", self.selected_logs)
        form.addRow("Scope", self.scope)
        form.addRow("Selected checks", self.selected_checks)
        controls = QHBoxLayout()
        self.analyze = QPushButton("Analyze read-only")
        self.cancel = QPushButton("Emergency stop")
        self.cancel.setEnabled(False)
        self.export_report = QPushButton("Export report")
        self.export_report.setEnabled(False)
        controls.addWidget(self.export_report)
        controls.addWidget(self.analyze)
        controls.addWidget(self.cancel)
        self.status = QLabel("Analysis status: IDLE")
        self.summary = QLabel("No report")
        self.summary.setWordWrap(True)
        self.provider = QLabel("Vulnerability intelligence: NOT_CONFIGURED")
        self.assessment_plan = QLabel(
            "Plan: scope → inventory → checks → findings → recommendations → verification"
        )
        self.assessment_plan.setWordWrap(True)
        self.audit_status = QLabel("Assessment history: no assessment saved yet")
        self.audit_status.setWordWrap(True)
        system_controls = QGridLayout()
        self.diagnostics = QPushButton("Read-only system diagnostics")
        self.network_authorization = QCheckBox(
            "Authorize one localhost TCP reachability check"
        )
        self.network_port = QLineEdit()
        self.network_port.setPlaceholderText("localhost port")
        self.network_check = QPushButton("Check authorized localhost endpoint")
        system_controls.addWidget(self.diagnostics, 0, 0, 1, 2)
        system_controls.addWidget(self.network_authorization, 1, 0, 1, 2)
        system_controls.addWidget(self.network_port, 2, 0)
        system_controls.addWidget(self.network_check, 2, 1)
        self.network_status = QLabel("NETWORK DISABLED")
        filters = QHBoxLayout()
        self.severity_filter = QComboBox()
        self.severity_filter.addItems(
            ("All severities", "INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL")
        )
        self.category_filter = QComboBox()
        self.category_filter.addItems(
            (
                "All categories",
                "SECRET_EXPOSURE",
                "INSECURE_CONFIGURATION",
                "DANGEROUS_CODE",
                "DEPENDENCY_CONFIGURATION",
                "LOG_SECURITY",
                "MALWARE_INDICATOR",
            )
        )
        filters.addWidget(self.severity_filter)
        filters.addWidget(self.category_filter)
        self.findings = QListWidget()
        self.findings.setAccessibleName("Security findings")
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText(
            "Select a finding to view redacted evidence and recommendation"
        )
        remediation_controls = QGridLayout()
        self.remediation_preview = QPushButton("Preview selected remediation")
        self.remediation_apply = QPushButton("Approve, apply, and verify")
        self.remediation_rollback = QPushButton("Rollback remediation")
        self.remediation_apply.setEnabled(False)
        self.remediation_rollback.setEnabled(False)
        remediation_controls.addWidget(self.remediation_preview, 0, 0, 1, 2)
        remediation_controls.addWidget(self.remediation_apply, 1, 0)
        remediation_controls.addWidget(self.remediation_rollback, 1, 1)
        self.remediation_status = QLabel("Remediation: no mutation approved")
        self.analyze.setObjectName("primary")
        self.cancel.setObjectName("danger")
        self.status.setObjectName("dashboardStatus")
        for detail in (self.provider, self.assessment_plan, self.audit_status, self.remediation_status,
                       self.network_status, self.status):
            detail.setWordWrap(True)
        self.content_layout.addWidget(_panel("Project scope", form, controls))
        self.content_layout.addWidget(_panel("Assessment", self.status, self.summary,
                                             self.provider, self.assessment_plan, self.audit_status))
        self.content_layout.addWidget(_panel("Local diagnostics", system_controls, self.network_status))
        self.content_layout.addWidget(_panel("Findings", filters, self.findings, self.details))
        self.content_layout.addWidget(_panel("Review changes", remediation_controls, self.remediation_status))

    def set_busy(self, busy: bool) -> None:
        self.analyze.setEnabled(not busy)
        self.workspace.setEnabled(not busy)
        self.analysis_type.setEnabled(not busy)
        self.selected_logs.setEnabled(not busy)
        self.ownership.setEnabled(not busy)
        self.objective.setEnabled(not busy)
        self.diagnostics.setEnabled(not busy)
        self.network_check.setEnabled(not busy)
        self.cancel.setEnabled(busy)
        if busy:
            self.status.setText("Analysis status: ANALYZING")


class LearningView(_LabeledView):
    """Visible review surface for controlled local learning."""

    def __init__(self) -> None:
        super().__init__(
            "Improve Virgo",
            "Inspect sources, review changes and train the local language model.",
            "Learning",
        )
        section_links = QGridLayout()
        self.section_links = {}
        for index, text in enumerate(("Knowledge", "Inspection", "Review changes", "Self-build", "SLM training")):
            action = QPushButton(text)
            section_links.addWidget(action, index // 3, index % 3, 1, 2 if index == 4 else 1)
            self.section_links[text] = action
        self._section_grid = section_links
        self._wide_sections = False
        self.section_links["SLM training"].setObjectName("primary")
        self.content_layout.addLayout(section_links)
        self.knowledge_heading = _label("Knowledge sources")
        self.content_layout.addWidget(self.knowledge_heading)
        form = _form()
        self.topic = QLineEdit()
        self.topic.setPlaceholderText("Knowledge topic")
        self.question = QLineEdit()
        self.question.setPlaceholderText(
            "Question Virgo cannot answer from verified knowledge"
        )
        self.scope_key = QLineEdit("default")
        self.document = QLineEdit()
        self.document.setPlaceholderText(
            "Absolute path to an explicitly approved text document"
        )
        form.addRow("Topic", self.topic)
        form.addRow("Question", self.question)
        form.addRow("Project scope", self.scope_key)
        form.addRow("Approved local source", self.document)
        self.network = QLabel("INTERNET RESEARCH: DISABLED / PROVIDER NOT_CONFIGURED")
        self.gap = QLabel("Knowledge gap: not evaluated")
        self.permission = QLabel("Research permission: not requested")
        for label in (self.network, self.gap, self.permission):
            label.setWordWrap(True)
            label.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
            )
        permission_controls = QGridLayout()
        self.detect = QPushButton("Detect knowledge gap")
        self.request = QPushButton("Request local research permission")
        self.deny = QPushButton("Deny")
        self.approve = QPushButton("Allow once and inspect source")
        permission_controls.addWidget(self.detect, 0, 0)
        permission_controls.addWidget(self.request, 0, 1)
        permission_controls.addWidget(self.deny, 1, 0)
        permission_controls.addWidget(self.approve, 1, 1)
        self.claims = QListWidget()
        self.claims.setMinimumHeight(100)
        self.claims.setAccessibleName("Candidate knowledge claims")
        self.details = QTextEdit()
        self.details.setMinimumHeight(110)
        self.details.setReadOnly(True)
        self.details.setPlaceholderText(
            "Source, quality reasons, confidence, and contradictions"
        )
        review_controls = QGridLayout()
        self.accept = QPushButton("Accept verified proposal")
        self.reject = QPushButton("Reject proposal")
        self.retrieve = QPushButton("Retrieve verified knowledge")
        self.forget = QPushButton("Forget selected knowledge")
        review_controls.addWidget(self.accept, 0, 0)
        review_controls.addWidget(self.reject, 0, 1)
        review_controls.addWidget(self.retrieve, 1, 0)
        review_controls.addWidget(self.forget, 1, 1)
        self.accept.setEnabled(False)
        self.status = QLabel("Learning status: IDLE")
        self.status.setWordWrap(True)
        self.status.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )
        self.content_layout.addLayout(form)
        self.content_layout.addWidget(self.network)
        self.content_layout.addWidget(self.gap)
        self.content_layout.addWidget(self.permission)
        self.content_layout.addLayout(permission_controls)
        self.content_layout.addWidget(_label("Review claims"))
        self.content_layout.addWidget(self.claims, stretch=1)
        self.content_layout.addWidget(self.details, stretch=1)
        self.content_layout.addLayout(review_controls)
        self.content_layout.addWidget(self.status)
        self.inspection_heading = _label("Self-inspection")
        self.content_layout.addWidget(self.inspection_heading)
        inspection_form = _form()
        self.inspection_root = QLineEdit()
        self.inspection_root.setPlaceholderText("Absolute authorized repository path")
        self.inspection_authorization = QCheckBox(
            "I authorize bounded read-only inspection of this exact repository"
        )
        self.inspection_categories = QLabel(
            "Static, dependencies, architecture, performance, security, tests, failures"
        )
        self.inspection_categories.setWordWrap(True)
        inspection_form.addRow("Repository", self.inspection_root)
        inspection_form.addRow("Authorization", self.inspection_authorization)
        inspection_form.addRow("Categories", self.inspection_categories)
        inspection_controls = QHBoxLayout()
        self.inspect = QPushButton("Run bounded self-inspection")
        self.cancel_inspection = QPushButton("Cancel inspection")
        self.cancel_inspection.setEnabled(False)
        inspection_controls.addWidget(self.inspect)
        inspection_controls.addWidget(self.cancel_inspection)
        self.inspection_findings = QListWidget()
        self.inspection_findings.setMinimumHeight(100)
        self.inspection_findings.setAccessibleName("Self-inspection findings")
        self.improvement = QTextEdit()
        self.improvement.setMinimumHeight(120)
        self.improvement.setReadOnly(True)
        self.improvement.setPlaceholderText(
            "Lessons, skill metadata, evaluations, and proposal-only improvements"
        )
        skill_controls = QHBoxLayout()
        self.accept_skill = QPushButton("Accept validated structured skill")
        self.reject_skill = QPushButton("Reject skill candidate")
        self.accept_skill.setEnabled(False)
        skill_controls.addWidget(self.accept_skill)
        skill_controls.addWidget(self.reject_skill)
        self.self_update_boundary = QLabel(
            "PRODUCTION SELF-MODIFICATION: DISABLED — Step 2 stops at risk-estimated proposals"
        )
        self.self_update_boundary.setWordWrap(True)
        self.self_update_boundary.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )
        self.content_layout.addLayout(inspection_form)
        self.content_layout.addLayout(inspection_controls)
        self.content_layout.addWidget(self.inspection_findings, stretch=1)
        self.content_layout.addWidget(self.improvement, stretch=1)
        self.content_layout.addLayout(skill_controls)
        self.content_layout.addWidget(self.self_update_boundary)
        self.review_heading = _label("Review proposed changes")
        self.content_layout.addWidget(self.review_heading)
        self.self_improvement_root = QLineEdit()
        self.self_improvement_target = QLineEdit()
        self.self_improvement_baseline = QLineEdit()
        self.self_improvement_content = QTextEdit()
        self.self_improvement_content.setMinimumHeight(120)
        self.self_improvement_content.setPlaceholderText(
            "Exact proposed UTF-8 content for the isolated approved target"
        )
        improvement_form = _form()
        improvement_form.addRow("Repository", self.self_improvement_root)
        improvement_form.addRow("Exact target", self.self_improvement_target)
        improvement_form.addRow("Baseline HEAD", self.self_improvement_baseline)
        improvement_form.addRow("Proposed content", self.self_improvement_content)
        self.prepare_improvement = QPushButton("Prepare diff for review")
        self.deny_improvement = QPushButton("Deny")
        self.apply_improvement = QPushButton("Approve and apply in isolation")
        self.accept_improvement = QPushButton("Accept verified candidate")
        self.rollback_improvement = QPushButton("Rollback candidate")
        self.cancel_improvement = QPushButton("Cancel at safe point")
        self.apply_improvement.setEnabled(False)
        self.accept_improvement.setEnabled(False)
        self.rollback_improvement.setEnabled(False)
        improvement_controls = QGridLayout()
        for index, button in enumerate(
            (
                self.prepare_improvement,
                self.deny_improvement,
                self.apply_improvement,
                self.accept_improvement,
                self.rollback_improvement,
                self.cancel_improvement,
            )
        ):
            improvement_controls.addWidget(button, index // 2, index % 2)
        self.self_improvement_status = QLabel("APPROVAL REQUIRED — NO CHANGES MADE YET")
        self.self_improvement_status.setWordWrap(True)
        self.self_improvement_status.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )
        self.self_improvement_report = QTextEdit()
        self.self_improvement_report.setMinimumHeight(150)
        self.self_improvement_report.setReadOnly(True)
        self.self_improvement_report.setPlaceholderText(
            "Problem, evidence, risk, exact files, diff, branch, tests, security, evaluation, and rollback"
        )
        self.content_layout.addLayout(improvement_form)
        self.content_layout.addLayout(improvement_controls)
        self.content_layout.addWidget(self.self_improvement_status)
        self.content_layout.addWidget(self.self_improvement_report, stretch=1)
        self.build_heading = _label("Self-build")
        self.content_layout.addWidget(self.build_heading)
        self.self_build_instruction = QLineEdit()
        self.self_build_instruction.setPlaceholderText("Specific change you want Virgo to make")
        self.self_build_target = QLineEdit()
        self.self_build_target.setPlaceholderText("Optional: Virgo can suggest a source file from your problem")
        self.content_layout.addWidget(self.self_build_instruction)
        self.content_layout.addWidget(self.self_build_target)
        self.self_build_inspect = QPushButton("Read and remember capabilities")
        self.self_build_plan = QPushButton("Review change plan")
        self.self_build_prepare = QPushButton("Build and test candidate")
        self.self_build_accept = QPushButton("I verified it — accept")
        self.self_build_reject = QPushButton("Reject candidate")
        self.self_build_forget = QPushButton("Delete capability memory")
        self.self_build_auto_install = QCheckBox("Install tested changes automatically")
        self.self_build_auto_install.setToolTip("For a requested source change, install after isolated tests pass.")
        self.self_build_accept.setEnabled(False)
        self.self_build_reject.setEnabled(False)
        self.self_build_prepare.setEnabled(False)
        build_controls = QGridLayout()
        for index, button in enumerate((self.self_build_inspect, self.self_build_plan, self.self_build_prepare,
                                        self.self_build_accept, self.self_build_reject,
                                        self.self_build_forget)):
            build_controls.addWidget(button, index // 2, index % 2)
        self.self_build_status = QLabel("Self-build: waiting for your command")
        self.self_build_status.setWordWrap(True)
        self.self_build_report = QTextEdit()
        self.self_build_report.setReadOnly(True)
        self.self_build_report.setMinimumHeight(130)
        self.content_layout.addLayout(build_controls)
        self.content_layout.addWidget(self.self_build_auto_install)
        self.content_layout.addWidget(self.self_build_status)
        self.content_layout.addWidget(self.self_build_report)
        self.training_heading = QLabel("Local SLM training")
        self.training_heading.setObjectName("sectionTitle")
        self.content_layout.addWidget(self.training_heading)
        self.conversation_learning_consent = QCheckBox(
            "Allow Virgo to save privacy-screened chat examples for my local SLM"
        )
        self.conversation_learning_consent.setToolTip(
            "Off by default. Only new conversations after consent can become review candidates."
        )
        self.conversation_auto_training = QCheckBox(
            "Automatically train only after I approve enough examples"
        )
        self.conversation_training_paused = QCheckBox(
            "Pause local SLM training at the next safe batch boundary"
        )
        self.import_legacy_candidates = QPushButton("Review older saved candidates")
        self.conversation_candidates = QListWidget()
        self.conversation_candidates.setAccessibleName("Conversation training candidates")
        self.conversation_candidates.setMaximumHeight(150)
        self.conversation_candidate_detail = QTextEdit()
        self.conversation_candidate_detail.setReadOnly(True)
        self.conversation_candidate_detail.setMaximumHeight(170)
        self.conversation_candidate_detail.setPlaceholderText(
            "Select a candidate to inspect its privacy and quality screening, prompt, and answer."
        )
        self.conversation_training_split = QComboBox()
        self.conversation_training_split.addItem("Training set", "train")
        self.conversation_training_split.addItem("Evaluation set", "evaluation")
        self.approve_conversation_candidate = QPushButton("Approve selected")
        self.reject_conversation_candidate = QPushButton("Reject selected")
        self.delete_conversation_candidate = QPushButton("Delete selected data")
        candidate_controls = QGridLayout()
        candidate_controls.addWidget(self.conversation_training_split, 0, 0)
        candidate_controls.addWidget(self.approve_conversation_candidate, 0, 1)
        candidate_controls.addWidget(self.reject_conversation_candidate, 0, 2)
        candidate_controls.addWidget(self.delete_conversation_candidate, 1, 1, 1, 2)
        self.train_conversation_slm = QPushButton("Train verified local SLM")
        self.conversation_training_history = QListWidget()
        self.conversation_training_history.setAccessibleName("Conversation SLM version history")
        self.conversation_training_history.setMaximumHeight(120)
        self.rollback_conversation_adapter = QPushButton("Roll back to previous verified adapter")
        self.training_status = QLabel("Conversation SLM: consent is off; no chats are being retained.")
        self.training_status.setWordWrap(True)
        self.conversation_training_note = QLabel(
            "Only explicitly approved pairs train the adapter. Virgo keeps normal chats and saved knowledge separate."
        )
        self.conversation_training_note.setWordWrap(True)
        self.content_layout.addWidget(self.conversation_learning_consent)
        self.content_layout.addWidget(self.conversation_auto_training)
        self.content_layout.addWidget(self.conversation_training_paused)
        self.content_layout.addWidget(self.import_legacy_candidates)
        self.candidates_heading = _label("Candidates awaiting review")
        self.content_layout.addWidget(self.candidates_heading)
        self.content_layout.addWidget(self.conversation_candidates)
        self.content_layout.addWidget(self.conversation_candidate_detail)
        self.content_layout.addLayout(candidate_controls)
        self.content_layout.addWidget(self.train_conversation_slm)
        self.training_history_heading = _label("Adapter versions and training history")
        self.content_layout.addWidget(self.training_history_heading)
        self.content_layout.addWidget(self.conversation_training_history)
        self.content_layout.addWidget(self.rollback_conversation_adapter)
        self.content_layout.addWidget(self.training_status)
        self.content_layout.addWidget(self.conversation_training_note)
        for button in (self.detect, self.inspect, self.prepare_improvement,
                       self.self_build_plan, self.train_conversation_slm):
            button.setObjectName("primary")
        for button in (self.delete_conversation_candidate, self.forget, self.self_build_forget):
            button.setObjectName("danger")
        for note in (self.status, self.self_build_status, self.training_status, self.self_improvement_status):
            note.setObjectName("dashboardStatus")
        for field in self.findChildren(QLineEdit):
            field.setMinimumHeight(28)
        for button in self.findChildren(QPushButton):
            button.setMinimumHeight(30)


    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = self.width() >= 795
        if self._wide_sections == wide:
            return
        self._wide_sections = wide
        for index, button in enumerate(self.section_links.values()):
            self._section_grid.removeWidget(button)
            if wide:
                self._section_grid.addWidget(button, 0, index)
            else:
                self._section_grid.addWidget(button, index // 3, index % 3, 1, 2 if index == 4 else 1)


class PersonalRuntimeView(_LabeledView):
    """Inspectable conversation-centric task, agent, and preference surface."""

    def __init__(self) -> None:
        super().__init__(
            "Tasks",
            "Plan a task, review its steps and choose which preferences to keep.",
        )
        self.objective = QLineEdit()
        self.objective.setPlaceholderText(
            "Ask Virgo to research, create, code, or plan"
        )
        self.plan = QTextEdit()
        self.plan.setReadOnly(True)
        self.status = QLabel("Task status: IDLE")
        self.prepare = QPushButton("Prepare task")
        self.approve = QPushButton("Approve exact task")
        self.run = QPushButton("Run")
        self.cancel = QPushButton("Cancel")
        controls = QHBoxLayout()
        for button in (self.prepare, self.approve, self.run, self.cancel):
            controls.addWidget(button)
        self.preference_key = QLineEdit("response_style")
        self.preference_value = QLineEdit()
        self.preference_value.setPlaceholderText("Explicit non-sensitive preference")
        self.remember = QPushButton("Remember / correct")
        self.forget = QPushButton("Forget")
        preference_controls = QGridLayout()
        preference_controls.addWidget(self.preference_key, 0, 0)
        preference_controls.addWidget(self.preference_value, 0, 1)
        preference_controls.addWidget(self.remember, 1, 0)
        preference_controls.addWidget(self.forget, 1, 1)
        self.preferences = QTextEdit()
        self.preferences.setReadOnly(True)
        self.providers = QLabel(
            "Local conversation: AVAILABLE | Vision/screen: NOT_CONFIGURED_DEFERRED | "
            "Browser/research/image/video: NOT_CONFIGURED"
        )
        self.providers.setWordWrap(True)
        self.plan.setPlaceholderText("Prepare a task to see its plan and required permissions.")
        self.plan.setAccessibleName("Task plan")
        self.preferences.setPlaceholderText("Your saved preferences will appear here.")
        self.prepare.setObjectName("primary")
        self.forget.setObjectName("danger")
        self.status.setObjectName("dashboardStatus")
        self.providers.setObjectName("muted")
        self.content_layout.addWidget(_panel("Task plan", self.objective, controls, self.status, self.plan))
        self.content_layout.addWidget(_panel("Saved preferences", preference_controls, self.preferences))
        self.content_layout.addWidget(self.providers)


class StageOneScreens(QWidget):
    """Phase 2 navigation host retaining the Phase 1 controller-facing API."""

    SCREEN_NAMES = (
        "Home",
        "Onboarding",
        "Conversation",
        "Projects",
        "Sessions",
        "Health",
        "Settings",
        "Permissions",
        "Diagnostics",
        "Creation",
        "Security",
        "Learning",
        "Personal AI",
        "USER",
    )

    def __init__(self, *, embedded: bool = False) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.onboarding = OnboardingView()
        self.conversation = ConversationView(embedded=embedded)
        self.projects = ProjectsView()
        self.sessions = SessionsView()
        self.health = HealthView()
        self.settings = SettingsView()
        motion_preferences = QSettings("Virgo AI", "Desktop")
        self.settings.reduced_motion.setChecked(
            motion_preferences.value(
                "reduced_motion", self.conversation.core._reduced, type=bool
            )
        )
        self.conversation.core.set_reduced_motion(
            self.settings.reduced_motion.isChecked()
        )
        self.settings.reduced_motion.toggled.connect(
            self.conversation.core.set_reduced_motion
        )
        self.settings.reduced_motion.toggled.connect(
            lambda value: motion_preferences.setValue("reduced_motion", value)
        )
        self.permissions = PermissionsView()
        self.diagnostics = DiagnosticsView()
        self.creation = CreationView()
        self.security = SecurityView()
        self.learning = LearningView()
        self.learning_scroll = QScrollArea()
        self.learning_scroll.setWidgetResizable(True)
        self.learning_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.learning_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.learning_scroll.setWidget(self.learning)
        for section, heading in (
            ("Knowledge", self.learning.knowledge_heading),
            ("Inspection", self.learning.inspection_heading),
            ("Review changes", self.learning.review_heading),
            ("Self-build", self.learning.build_heading),
            ("SLM training", self.learning.training_heading),
        ):
            self.learning.section_links[section].clicked.connect(
                lambda checked=False, anchor=heading: self._show_learning_section(anchor)
            )
        self.personal_ai = PersonalRuntimeView()
        self.users = _LabeledView(
            "Users", "Review activity shared with this workspace and decide which examples to keep.",
            "Activity",
        )
        self.users.activity_status = QLabel(
            "Shared tester activity appears here after the owner configures the remote service."
        )
        self.users.activity_status.setWordWrap(True)
        self.users.user_list = QListWidget()
        self.users.user_list.setAccessibleName("Users sharing Virgo activity")
        self.users.user_list.setMaximumHeight(140)
        self.users.message_list = QListWidget()
        self.users.message_list.setAccessibleName("Shared Virgo user messages")
        self.users.message_detail = QTextEdit()
        self.users.message_detail.setReadOnly(True)
        self.users.message_detail.setMinimumHeight(170)
        self.users.message_detail.setPlaceholderText(
            "Select a user message to inspect its prompt and Virgo answer."
        )
        self.users.include_in_slm = QPushButton("Need to SLM")
        self.users.exclude_from_slm = QPushButton("Don't need to SLM")
        self.users.refresh_activity = QPushButton("Refresh shared activity")
        decision_controls = QGridLayout()
        decision_controls.addWidget(self.users.include_in_slm, 0, 0)
        decision_controls.addWidget(self.users.exclude_from_slm, 0, 1)
        self.users.activity_status.setObjectName("dashboardStatus")
        self.users.include_in_slm.setToolTip("Mark this example for training review")
        self.users.exclude_from_slm.setToolTip("Exclude this example from training")
        self.users.refresh_activity.setObjectName("primary")
        self.users.content_layout.addWidget(self.users.activity_status)
        self.users.content_layout.addWidget(self.users.refresh_activity)
        self.users.content_layout.addWidget(_panel("Shared accounts", self.users.user_list))
        self.users.content_layout.addWidget(_panel(
            "Messages and tasks", self.users.message_list, self.users.message_detail, decision_controls
        ))
        self.users.content_layout.addStretch()
        self.stack = QStackedWidget()
        self.stack.setObjectName("desktopPages")
        self._page_names = self.SCREEN_NAMES[1:]
        for name, view in zip(
            self._page_names,
            (
                self.onboarding,
                self.conversation,
                self.projects,
                self.sessions,
                self.health,
                self.settings,
                self.permissions,
                self.diagnostics,
                self.creation,
                self.security,
                self.learning_scroll,
                self.personal_ai,
                self.users,
            ),
            strict=True,
        ):
            scroll = view
            if name in {"Creation", "Security", "Personal AI", "Settings", "USER"}:
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QScrollArea.Shape.NoFrame)
                scroll.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                )
                scroll.setWidget(view)
            self.stack.addWidget(scroll)
            screen = self.learning if view is self.learning_scroll else view
            screen.switch_view.clicked.connect(self._open_switcher)
        self.navigation = NavigationRail(self.SCREEN_NAMES, self.select_screen)
        for label, (button, target) in self.conversation.nav_buttons.items():
            if label == "Training":
                button.clicked.connect(self.focus_local_training)
            elif label != "Tools":
                button.clicked.connect(lambda checked=False, name=target: self.select_screen(name))
        for button, target in self.conversation.quick_actions.values():
            if target == "Web Search":
                button.clicked.connect(self.focus_web_search)
            else:
                button.clicked.connect(lambda checked=False, name=target: self.select_screen(name))
        self.switcher = QMenu(self)
        self.switcher.setAccessibleName("Switch dashboard")
        for title, destination in (
            ("Home", "Home"), ("Chat", "Conversation"), ("Projects", "Projects"),
            ("Conversations", "Sessions"), ("Tasks", "Personal AI"),
            ("Code and build", "Creation"), ("Security", "Security"),
            ("Improve Virgo", "Learning"), ("Users", "USER"),
            ("Device setup", "Onboarding"), ("System health", "Health"),
            ("Permissions", "Permissions"), ("Diagnostics", "Diagnostics"), ("Settings", "Settings"),
        ):
            if destination in ("Creation", "Onboarding"):
                self.switcher.addSeparator()
            self.switcher.addAction(title, lambda checked=False, name=destination: self.select_screen(name))
        self.switcher.addSeparator()
        self.switcher.addAction("SLM training", self.focus_local_training)
        self.switcher.addAction("Self-build", lambda: self._show_learning_section(self.learning.build_heading))
        self.switch_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.switch_shortcut.activated.connect(self._open_switcher)
        self.conversation.view_all.clicked.connect(lambda: self.select_screen("Sessions"))
        self.conversation.profile.clicked.connect(lambda: self.select_screen("Settings"))
        self.conversation.notifications.clicked.connect(lambda: self.select_screen("Health"))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.navigation.hide()
        layout.addWidget(self.conversation.sidebar, 1)
        layout.addWidget(self.stack, 4)
        tools_menu = QMenu(self)
        tools_menu.addAction("Search the web", self.focus_web_search)
        tools_menu.addAction("Local SLM training", self.focus_local_training)
        for label, page in (
            ("Code & build", "Creation"),
            ("Memory & learning", "Learning"),
            ("Security", "Security"),
            ("Conversation history", "Sessions"),
            ("System health", "Health"),
            ("Permissions", "Permissions"),
            ("Diagnostics", "Diagnostics"),
        ):
            tools_menu.addAction(label, lambda checked=False, name=page: self.select_screen(name))
        self.conversation.nav_buttons["Tools"][0].setMenu(tools_menu)
        tools_menu.addAction("Self-build", lambda: self._show_learning_section(self.learning.build_heading))
        self.conversation.collapse.clicked.connect(self.toggle_sidebar)
        self.sidebar_shortcut = QShortcut(QKeySequence("Ctrl+B"), self)
        self.sidebar_shortcut.activated.connect(self.toggle_sidebar)
        self.conversation.body.currentChanged.connect(self._sync_chat_navigation)
        self.select_screen("Home")

    def _open_switcher(self) -> None:
        trigger = self.sender()
        if isinstance(trigger, QPushButton):
            self.switcher.popup(trigger.mapToGlobal(trigger.rect().bottomLeft()))
        else:
            self.switcher.popup(self.mapToGlobal(QPoint(
                max(12, (self.width() - self.switcher.sizeHint().width()) // 2), 22
            )))

    def _show_learning_section(self, heading: QLabel) -> None:
        if heading is self.learning.training_heading:
            self.focus_local_training()
            return
        self.select_screen("Learning")
        QTimer.singleShot(0, self, lambda: self.learning_scroll.verticalScrollBar().setValue(heading.y() - 14))

    def _sync_chat_navigation(self, index: int) -> None:
        if self.stack.currentWidget() is self.conversation:
            self._selected_name = "Conversation" if index else "Home"
            self.navigation.select(self._selected_name)

    def focus_local_training(self) -> None:
        self.select_screen("Learning")
        # The first visit reflows wrapped labels once the viewport is visible.
        QTimer.singleShot(0, self, self._reveal_local_training)

    def _reveal_local_training(self) -> None:
        if self.stack.currentWidget() is self.learning_scroll:
            self.learning.conversation_learning_consent.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.learning_scroll.verticalScrollBar().setValue(self.learning.training_heading.y() - 16)

    def focus_web_search(self) -> None:
        self.select_screen("Conversation")
        editor = self.conversation.text_input
        draft = editor.toPlainText()
        if not draft.casefold().startswith("search web for "):
            editor.setText("Search web for " + draft)
        editor.setFocus()

    def toggle_sidebar(self) -> None:
        sidebar = self.conversation.sidebar
        sidebar.setHidden(not sidebar.isHidden())
        self.conversation.collapse.setToolTip(
            "Show sidebar (Ctrl+B)" if sidebar.isHidden() else "Hide sidebar (Ctrl+B)"
        )

    def select_screen(self, name: str) -> None:
        if name not in self.SCREEN_NAMES:
            raise ValueError(f"Unknown Stage 1 screen: {name}")
        actual = "Conversation" if name == "Home" else name
        if actual != "Conversation" and self.conversation.sidebar.isHidden():
            self.toggle_sidebar()
        self.stack.setCurrentIndex(self._page_names.index(actual))
        if actual == "Learning":
            self.learning_scroll.verticalScrollBar().setValue(0)
        if actual == "Conversation":
            self.conversation.body.setCurrentIndex(0 if name == "Home" else 1)
        self._selected_name = name
        self.navigation.select(name)
        for label, (button, target) in self.conversation.nav_buttons.items():
            active = target == actual
            if label == "Tools":
                active = actual in {"Creation", "Security", "Diagnostics", "Permissions", "Health", "Onboarding"}
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)

    def currentIndex(self) -> int:  # noqa: N802
        return self.SCREEN_NAMES.index(self._selected_name)

    def currentWidget(self) -> QWidget:  # noqa: N802
        """Retain the former tab host's presentation-only query API."""
        current = self.stack.currentWidget()
        assert current is not None
        if isinstance(current, QScrollArea) and current.widget() in (self.settings, self.users):
            return current.widget()
        return current

    def tabText(self, index: int) -> str:  # noqa: N802
        return self.SCREEN_NAMES[index]
