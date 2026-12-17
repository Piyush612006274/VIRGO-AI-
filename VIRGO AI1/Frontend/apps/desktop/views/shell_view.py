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
QWidget#appShell, QWidget#voiceFirstDashboard, QWidget#listeningHome, QWidget#desktopPages, QFrame#listeningMain, QFrame#listeningSidebar { background: #212121; color: #ececec; }
QFrame#listeningSidebar { background: #171717; border-right: 1px solid #252525; }
QFrame#listeningSidebar QLabel { background: transparent; }
QLabel#listeningBrand { font-size: 18px; font-weight: 650; color: white; }
QPushButton#sideNav { text-align: left; background: transparent; border: 0; border-radius: 8px; padding: 6px 10px; color: #dedede; font-size: 13px; }
QPushButton#sideNav:hover, QPushButton#sideNav[active="true"] { background: #2b2b2b; }
QListWidget#recentSessions { background: transparent; border: 0; color: #bcbcbc; font-size: 12px; }
QPushButton#plainButton { background: transparent; border: 0; text-align: left; color: white; }
QPushButton#profileButton { background: transparent; border: 0; border-radius: 8px; padding: 8px; text-align: left; color: white; }
QPushButton#iconButton, QPushButton#composerIcon { background: transparent; border: 0; border-radius: 8px; color: #d5d5d5; min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; font-size: 18px; }
QPushButton#modelButton { background: transparent; border: 0; border-radius: 8px; padding: 6px 12px; color: #d5d5d5; font-size: 13px; }
QLabel#orbState { background: transparent; color: #f7f7f8; font-size: 20px; font-weight: 600; }
QWidget#chatOrbRow { background: #212121; }
QWidget#chatPage, QStackedWidget#chatDisplay, QWidget#expandedOrbPage { background: #212121; }
QPushButton#jumpToLatest { background: #303030; border: 1px solid #494949; border-radius: 14px; padding: 5px 14px; color: #ececec; }
QPushButton#jumpToLatest:hover { background: #414141; }
QLabel#listeningSubtitle { background: transparent; color: #9a9a9a; font-size: 13px; }
QLabel#listeningPrompt { background: transparent; border: 0; padding: 4px; color: #ececec; font-size: 24px; font-weight: 600; }
QPushButton#quickAction { background: #1c1c1c; border: 1px solid #303030; border-radius: 10px; color: #e5e5e5; text-align: left; padding: 8px 10px; font-size: 12px; min-height: 30px; }
QPushButton#quickAction:hover { background: #222225; }
QScrollArea#chatHistory { background: transparent; border: 0; }
QScrollArea#chatHistory QWidget#chatViewport { background: #212121; }
QScrollArea#chatHistory QScrollBar:vertical { background: #212121; }
QWidget#chatContent, QWidget#readingColumn, QWidget#messageRow { background: #212121; }
QScrollArea#chatHistory QScrollBar::handle:vertical { background: #555; }
QScrollArea#chatHistory QScrollBar::add-page:vertical, QScrollArea#chatHistory QScrollBar::sub-page:vertical { background: transparent; }
QScrollArea#chatHistory QScrollBar::add-line:vertical, QScrollArea#chatHistory QScrollBar::sub-line:vertical { height: 0; }
QWidget#chatHistoryViewport { background: #212121; }
QWidget#userMessage, QFrame#userMessage { background: #303030; border: 0; border-radius: 20px; }
QWidget#assistantMessage, QFrame#assistantMessage { background: transparent; border: 0; }
QLabel#messageSpeaker { background: transparent; color: #f5f5f5; font-size: 11px; font-weight: 600; }
QPushButton#copyMessage { background: transparent; border: 0; border-radius: 6px; padding: 2px 6px; color: #aaa; min-height: 18px; }
QPushButton#copyMessage:hover { background: #343434; color: white; }
QLabel#messageMarkdown, QTextBrowser#messageMarkdown { background: transparent; border: 0; padding: 0; color: #ececec; font-size: 16px; selection-background-color: #454545; }
QTextBrowser#messageMarkdown p { margin: 3px 0; }
QTextBrowser#messageMarkdown pre, QPlainTextEdit#messageCode { background: #111111; border: 1px solid #303030; border-radius: 10px; color: #e5e5e5; padding: 8px; font-family: Consolas, 'Cascadia Code', monospace; font-size: 13px; }
QFrame#messageComposer { background: #303030; border: 1px solid #383838; border-radius: 20px; }
QPushButton#sideNav:focus, QPushButton#iconButton:focus, QFrame#messageComposer QPushButton:focus { outline: none; border: 1px solid #a0a0a0; }
QFrame#messageComposer QPushButton:hover, QPushButton#iconButton:hover, QPushButton#modelButton:hover { background: #3b3b3b; }
QFrame#messageComposer QPushButton { background: transparent; border: 0; border-radius: 8px; }
QPushButton#microphoneButton:checked { border-color: #777; }
QPlainTextEdit#conversationInput { background: transparent; border: 0; border-radius: 25px; padding: 0 4px; color: #ececec; font-size: 15px; }
QFrame#messageComposer QPushButton#sendButton { background: white; color: #08080a; border: 0; border-radius: 16px; padding: 0; min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; }
""")
