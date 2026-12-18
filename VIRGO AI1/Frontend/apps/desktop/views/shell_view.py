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
        self.content = StageOneScreens(embedded=True)
        self.status = StatusBarWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SHELL_SPACING)
        self.header.hide()
        layout.addWidget(self.content, stretch=1)
        self.status.hide()
        self.setStyleSheet(PHASE_TWO_STYLE + """
QFrame#listeningMain, QStackedWidget#desktopPages { background: #101119; }
QWidget#listeningHome {
    background: qradialgradient(cx:0.5, cy:0.26, radius:0.38, fx:0.5, fy:0.26,
        stop:0 #24203e, stop:0.56 #19192d, stop:1 #101119);
}
QFrame#listeningSidebar { background: #161722; border-right: 1px solid #292c3d; }
QLabel#listeningBrand { font-size: 23px; font-weight: 700; color: #faf9ff; }
QPushButton#sideNav, QPushButton#profileButton, QPushButton#plainButton {
    text-align: left; background: transparent; border: 1px solid transparent;
    border-radius: 9px; padding: 7px 10px; color: #d2d5e6;
}
QPushButton#profileButton { background: #202233; border-color: #303347; font-weight: 600; }
QPushButton#newChat { padding: 9px 12px; text-align: left; }
QPushButton#sideNav:hover, QPushButton#plainButton:hover, QPushButton#profileButton:hover { background: #272a40; }
QPushButton#sideNav[active="true"] { background: #343051; color: #efeaff; border-color: #484066; font-weight: 650; }
QPushButton#sideNav:focus, QPushButton#profileButton:focus, QPushButton#plainButton:focus { border-color: #ab98fb; }
QPushButton#plainButton { font-size: 13px; color: #bbaeff; }
QLabel#recentHeading { padding: 8px 8px 4px; font-size: 10px; color: #a4a9c3; }
QListWidget#recentSessions { background: transparent; border: 0; color: #b8bdd1; font-size: 13px; padding: 0; }
QListWidget#recentSessions::item { padding: 6px 9px; }
QLabel#chatHeading { font-weight: 650; font-size: 16px; padding: 4px; }
QPushButton#iconButton, QPushButton#switchView {
    background: transparent; border: 1px solid transparent; border-radius: 9px;
    color: #b3b8d2; padding: 4px 8px;
}
QPushButton#iconButton { min-width: 24px; max-width: 24px; min-height: 26px; font-size: 17px; }
QPushButton#switchView { color: #bebada; font-size: 12px; }
QPushButton#iconButton:hover, QPushButton#switchView:hover { background: #222537; border-color: #3b3e55; }
QPushButton#modelButton { color: #e0d8ff; background: #252238; border: 1px solid #494165; border-radius: 10px; padding: 7px 11px; font-size: 13px; }
QPushButton#modelButton:hover { background: #353053; }
QPushButton#iconButton:focus, QPushButton#modelButton:focus, QPushButton#switchView:focus { border-color: #baadfe; }
QLabel#orbState { color: #93deda; font-size: 14px; font-weight: 600; }
QLabel#listeningSubtitle { color: #afb4cb; font-size: 14px; }
QLabel#listeningPrompt { color: #f6f5ff; font-size: 28px; font-weight: 650; }
QPushButton#quickAction {
    background: #191c2a; border: 1px solid #33364b; border-radius: 12px;
    color: #e8e7f1; text-align: left; padding: 0;
}
QLabel#actionTitle { font-size: 14px; color: #efedf9; font-weight: 600; }
QLabel#actionDetail { font-size: 13px; color: #aeb2ca; }
QPushButton#quickAction:hover { border-color: #877bbd; background: #27243b; }
QPushButton#quickAction:focus { border-color: #b9a9ff; }
QLabel#messageSpeaker { color: #e1ddff; font-size: 12px; font-weight: 600; }
QLabel#stepLabel { color: #c1c6dd; font-size: 13px; padding: 3px 2px; }
QLabel#stepNumber { color: #c4b4ff; font-size: 12px; font-weight: 600; background: #322e4b; border-radius: 11px; }
QTextEdit#codeOutput { font-family: 'Cascadia Mono', Consolas, monospace; font-size: 13px; }
""")
