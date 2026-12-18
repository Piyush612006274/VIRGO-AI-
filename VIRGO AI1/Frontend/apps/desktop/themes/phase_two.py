"""Central Phase 2 presentation tokens and native Qt stylesheet."""

BACKGROUND, SURFACE, RAISED = "#101119", "#181a26", "#232636"
CYAN, BLUE, VIOLET = "#7cdedc", "#90b9ff", "#bba9ff"
GREEN, AMBER, RED = "#75e1bb", "#f5c879", "#ff93a2"
TEXT, MUTED, LINE = "#f3f3fa", "#abb0c6", "#34374a"
SPACING, RADIUS, MOTION_MS = 12, 12, 700

PHASE_TWO_STYLE = """
QWidget { color: #f3f3fa; background-color: #101119; font-size: 14px; selection-color: white; selection-background-color: #504683; }
QLabel, QCheckBox { background: transparent; }
QFrame#panel, QFrame#navigationRail, QFrame#virgoCore, QFrame#activityRail, QFrame#workPanel {
    background: #181a26; border: 1px solid #303347; border-radius: 14px;
}
QLabel#applicationTitle { color: #7cdedc; font-size: 20px; font-weight: 700; }
QLabel#headerTagline { color: #abb0c6; font-size: 11px; font-weight: 600; }
QLabel#screenTitle { color: #f8f8ff; font-size: 25px; font-weight: 700; }
QLabel#screenDescription { color: #b1b5c9; font-size: 14px; padding-bottom: 5px; }
QLabel#screenCategory, QLabel#recentHeading { color: #afa2ee; font-size: 11px; font-weight: 700; letter-spacing: 1.3px; }
QLabel#sectionTitle { color: #e8e3ff; font-size: 16px; font-weight: 650; padding-top: 6px; }
QLabel#panelTitle { color: #edeafa; font-weight: 650; font-size: 15px; }
QLabel#muted { color: #abb0c6; font-size: 13px; }
QLabel#dashboardStatus { color: #c9c4ee; background: #1e1f30; border-radius: 8px; padding: 8px 12px; }
QPushButton { background: #232636; border: 1px solid #3c4057; border-radius: 9px; padding: 8px 11px; min-height: 18px; font-weight: 500; }
QPushButton:hover { background: #2f3249; border-color: #77779c; }
QPushButton:pressed { background: #393453; }
QPushButton:checked { background: #373053; border-color: #8775d3; }
QPushButton#primary, QPushButton#newChat {
    color: #17142c; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #c7b7ff, stop:1 #a99af7);
    border: 1px solid #b8a8ff; font-weight: 650;
}
QPushButton#primary:hover, QPushButton#newChat:hover { background: #cec2ff; }
QPushButton#primary:pressed, QPushButton#newChat:pressed { background: #9682ea; }
QPushButton#primary:focus, QPushButton#newChat:focus { border-color: white; }
QPushButton#danger { border-color: #764351; color: #ffb7c2; background: #301d2b; }
QPushButton#danger:hover { background: #512d3c; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled {
    color: #9096ac; background: #1a1c2a; border-color: #2b2e41;
}
QPushButton:focus, QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus, QCheckBox:focus { border-color: #af9df9; }
QLineEdit, QTextEdit, QListWidget, QComboBox {
    color: #eff0f8; background: #11131e; border: 1px solid #383c52; border-radius: 9px;
    padding: 8px; placeholder-text-color: #939ab5;
}
QComboBox:disabled, QLineEdit:disabled, QCheckBox:disabled { color: #98a0b9; }
QComboBox QAbstractItemView, QMenu { color: #eef0fb; background: #1b1e2d; padding: 5px; border: 1px solid #41455e; }
QMenu::item { padding: 7px 22px; border-radius: 5px; }
QMenu::item:selected { background: #3e375e; }
QMenu::separator { height: 1px; background: #393c51; margin: 5px; }
QToolTip { background: #272a3d; color: #f6f6ff; border: 1px solid #464961; padding: 5px; }
QCheckBox { spacing: 9px; padding: 4px 0; border: 1px solid transparent; border-radius: 5px; }
QCheckBox::indicator { width: 15px; height: 15px; }
QCheckBox::indicator:unchecked { background: #151725; border: 1px solid #8f93aa; border-radius: 4px; }
QCheckBox::indicator:unchecked:disabled { border-color: #575c73; }
QListWidget::item { padding: 8px; border-radius: 6px; }
QListWidget::item:hover { background: #232639; }
QListWidget::item:selected { background: #373254; color: #fff; }
QScrollArea, QScrollArea QWidget#qt_scrollarea_viewport { border: none; background: #101119; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle { background: #515570; border-radius: 4px; }
QScrollBar::handle:vertical { min-height: 30px; }
QScrollBar::handle:horizontal { min-width: 30px; }
QScrollBar::handle:hover { background: #8276b4; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QProgressBar { background: #11131e; border: 1px solid #3c4057; border-radius: 5px; text-align: center; }
QProgressBar::chunk { background: #6652b9; border-radius: 4px; }
QGroupBox { background: #181a26; border: 1px solid #34374a; border-radius: 12px; margin-top: 14px; padding-top: 12px; }
QGroupBox::title { color: #d7cdff; font-weight: 650; subcontrol-origin: margin; left: 12px; padding: 0 5px; }
"""


PHASE_TWO_STYLE += r"""
/* Voice dashboard */
QWidget#appShell { background: #101119; }
QLabel#brandLabel { color: #f4f1ff; font-size: 16px; font-weight: 760; }
QLabel#railStatus { color: #55e39d; font-size: 11px; padding: 4px 0 8px 2px; }
QLabel#railSection { color: #6e7790; font-size: 9px; font-weight: 720; letter-spacing: 1.2px; }
QFrame#navigationRail { background: #080c18; border: 1px solid #1c2140; border-radius: 14px; }
QFrame#navigationRail QPushButton { background: #0a1020; border: 1px solid #151d35; border-radius: 9px; padding: 9px 10px; text-align: left; color: #dfe6f5; }
QFrame#navigationRail QPushButton:hover { background: #121933; border-color: #704cff; }
QFrame#navigationRail QPushButton:checked { background: #171331; border-color: #a65cff; color: #ffffff; }
QWidget#voiceFirstDashboard { background: #101119; }
QFrame#dashboardRail, QWidget#dashboardRail { background: transparent; }
QFrame#systemStateCard, QFrame#focusCard, QFrame#contextCard, QFrame#shortcutsCard, QFrame#madeForYouCard, QFrame#trustSafetyCard, QFrame#memoryCard, QFrame#capabilitiesCard, QFrame#liveActivityCard, QFrame#currentActionCard {
    background: #090e1b; border: 1px solid #1a2140; border-radius: 13px;
}
QLabel#cardEyebrow { color: #9ba4bb; font-size: 10px; font-weight: 720; letter-spacing: .4px; }
QLabel#cardValue { color: #f5f3ff; font-size: 13px; font-weight: 720; }
QLabel#cardDetail { color: #7f89a3; font-size: 10px; line-height: 1.3; }
QLabel#greetingTitle { color: #f7f5ff; font-size: 26px; font-weight: 760; }
QLabel#greetingSubtitle { color: #8993ab; font-size: 12px; }
QFrame#voiceWorkspace { background: #060a15; border: 1px solid #171d37; border-radius: 16px; }
QFrame#voiceOrb { background: transparent; border: none; }
QLabel#orbState { color: #f6efff; font-size: 22px; font-weight: 760; letter-spacing: .8px; }
QPushButton#modePill, QCheckBox#modePill { background: #0a1020; border: 1px solid #262b4e; border-radius: 15px; padding: 8px 12px; color: #d9d8e9; }
QPushButton#modePill:hover, QCheckBox#modePill:hover { border-color: #9d57ff; }
QCheckBox#modePill::indicator { width: 0px; height: 0px; }
QLabel#modePillLabel { color: #c8b8ff; background: #0b1020; border: 1px solid #32295e; border-radius: 15px; padding: 8px 12px; }
QLabel#cardTitle { color: #f0eefe; font-size: 11px; font-weight: 720; }
QLabel#currentAction { color: #818aa2; font-size: 11px; }
QTextEdit#conversationTranscript { background: #060a14; border: 1px solid #171d34; border-radius: 10px; padding: 8px; color: #dde4f1; }
QLineEdit#conversationInput { background: #070c18; border: 1px solid #202744; border-radius: 19px; padding: 10px 14px; color: #e9edf7; }
QPushButton#sendButton { background: #6f38ff; border: 1px solid #995dff; border-radius: 19px; min-width: 40px; min-height: 30px; font-size: 16px; }
QPushButton#sendButton:hover { background: #7e49ff; }
QPushButton#dangerButton { background: #0a1020; border: 1px solid #3c2c57; border-radius: 16px; padding: 8px 11px; color: #c9b7d8; }
QPushButton#dangerButton:enabled:hover { border-color: #ff5c75; color: #ffe5ea; }
QFrame#capabilityTile { background: #0a1020; border: 1px solid #171f39; border-radius: 9px; }
QLabel#tileName { color: #ced6e6; font-size: 9px; font-weight: 620; }
QLabel#viewAll { color: #8f78c6; font-size: 9px; padding-top: 3px; }

"""
