"""Composed presentation-only view for the desktop foundation."""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QVBoxLayout, QWidget

from apps.desktop.themes.phase_two import PHASE_TWO_STYLE
from apps.desktop.views.stage_one import StageOneScreens
from apps.desktop.widgets import HeaderWidget, StatusBarWidget

SHELL_MARGIN = 14
SHELL_SPACING = 10


class ShellView(QWidget):
    """Compose exactly one header, content area, and status area."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("appShell")
        self.setFont(QFont("Segoe UI", 11))
        self.header = HeaderWidget()
        self.content = StageOneScreens()
        self.status = StatusBarWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            SHELL_MARGIN, SHELL_MARGIN, SHELL_MARGIN, SHELL_MARGIN
        )
        layout.setSpacing(SHELL_SPACING)
        self.header.hide()
        layout.addWidget(self.content, stretch=1)
        self.status.hide()
        self.setStyleSheet(PHASE_TWO_STYLE + """
QWidget#appShell, QWidget#voiceFirstDashboard { background: #000000; }
QWidget { font-family: "Segoe UI"; }
QLabel#orbState { background: #000000; font-size: 13px; color: #90a6b9; }
QTextEdit#conversationTranscript { background: #07090e; border: 1px solid #18202b; border-radius: 18px; padding: 18px; font-size: 16px; }
""")
