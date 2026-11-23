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
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SHELL_SPACING)
        self.header.hide()
        layout.addWidget(self.content, stretch=1)
        self.status.hide()
        self.setStyleSheet(PHASE_TWO_STYLE + """
QWidget#appShell, QWidget#voiceFirstDashboard, QWidget#listeningHome, QWidget#desktopPages, QFrame#listeningMain, QFrame#listeningSidebar { background: #080808; color: #f7f7f8; }
QFrame#listeningSidebar { border-right: 1px solid #242426; }
QFrame#listeningSidebar QLabel { background: transparent; }
QLabel#listeningBrand { font-size: 24px; font-weight: 700; color: white; }
QPushButton#sideNav { text-align: left; background: transparent; border: 0; border-radius: 17px; padding: 13px 20px; color: #f2f2f3; font-size: 16px; }
QPushButton#sideNav:hover, QPushButton#sideNav[active="true"] { background: #242424; }
QListWidget#recentSessions { background: transparent; border: 0; color: #ddd; font-size: 14px; }
QPushButton#plainButton { background: transparent; border: 0; text-align: left; color: white; }
QPushButton#profileButton { background: #141416; border: 1px solid #303033; border-radius: 17px; padding: 12px; text-align: left; color: white; }
QPushButton#iconButton, QPushButton#composerIcon { background: #171717; border: 1px solid #303033; border-radius: 19px; color: white; min-width: 38px; min-height: 38px; font-size: 22px; }
QPushButton#modelButton { background: #09090b; border: 1px solid #555558; border-radius: 20px; min-height: 24px; padding: 8px 24px; color: white; font-size: 16px; }
QLabel#orbState { background: transparent; color: #a3a3a3; font-size: 14px; font-weight: 500; }
QWidget#chatOrbRow { background: #080808; }
QLabel#listeningSubtitle { background: transparent; color: #aeaeaf; font-size: 20px; }
QLabel#listeningPrompt { background: #171717; border: 1px solid #48484a; border-radius: 30px; padding: 16px; color: white; font-size: 23px; }
QPushButton#quickAction { background: #171717; border: 1px solid #454547; border-radius: 18px; color: white; text-align: left; padding: 13px; font-size: 14px; min-height: 54px; }
QPushButton#quickAction:hover { background: #222225; }
QScrollArea#chatHistory { background: #080808; border: 0; }
QWidget#userMessage, QFrame#userMessage { background: #171717; border: 1px solid #303030; border-radius: 16px; }
QWidget#assistantMessage, QFrame#assistantMessage { background: transparent; border: 0; }
QLabel#messageSpeaker { color: #f5f5f5; font-size: 13px; font-weight: 650; }
QPushButton#copyMessage { background: #202020; border: 1px solid #383838; border-radius: 10px; padding: 4px 9px; color: #a3a3a3; min-height: 20px; }
QTextBrowser#messageMarkdown { background: transparent; border: 0; color: #eeeeee; font-size: 15px; selection-background-color: #454545; }
QTextBrowser#messageMarkdown p { margin: 3px 0; }
QTextBrowser#messageMarkdown pre, QPlainTextEdit#messageCode { background: #111111; border: 1px solid #303030; border-radius: 10px; color: #e5e5e5; padding: 8px; font-family: Consolas, 'Cascadia Code', monospace; font-size: 13px; }
QFrame#messageComposer { background: #171717; border: 1px solid #474747; border-radius: 32px; }
QFrame#messageComposer QPushButton { background: #202020; border: 1px solid #383838; border-radius: 16px; }
QPushButton#microphoneButton:checked { border-color: #777; }
QLineEdit#conversationInput { background: transparent; border: 0; border-radius: 25px; padding: 15px 18px; color: white; font-size: 17px; min-height: 34px; }
QFrame#messageComposer QPushButton#sendButton { background: white; color: #08080a; border: 0; border-radius: 26px; padding: 0; min-width: 54px; max-width: 54px; min-height: 54px; max-height: 54px; }
""")
