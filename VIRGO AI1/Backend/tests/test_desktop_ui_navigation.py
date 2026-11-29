from apps.desktop.views.stage_one import StageOneScreens
from apps.desktop.widgets.reference_orb import ReferenceOrbWidget
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QPlainTextEdit, QTextBrowser


def test_home_and_chat_have_separate_transcript_states(app):
    screens = StageOneScreens()
    screens.conversation.append_message("Virgo", "A saved greeting")

    screens.select_screen("Home")
    assert screens.conversation.body.currentIndex() == 0

    screens.select_screen("Conversation")
    assert screens.conversation.body.currentIndex() == 1


def test_cybersecurity_and_improve_actions_route_to_real_screens(app):
    screens = StageOneScreens()
    assert screens.conversation.nav_buttons["Cybersecurity"][1] == "Security"
    assert screens.conversation.quick_actions["Check Security"][1] == "Security"
    assert screens.conversation.quick_actions["Improve Virgo"][1] == "Learning"


def test_desktop_uses_original_state_driven_orb_assets(app):
    screens = StageOneScreens()
    assert isinstance(screens.conversation.core, ReferenceOrbWidget)
    screens.conversation.set_voice_state("thinking")
    assert screens.conversation.core.mode == "thinking"
    screens.conversation.set_voice_state("idle")
    assert screens.conversation.voice_state.text() == "Ready"


def test_orb_double_click_replaces_only_chat_messages(app):
    screens = StageOneScreens()
    screens.select_screen("Conversation")
    chat = screens.conversation
    chat.append_message("User", "A saved message")
    chat.core.double_clicked.emit()
    assert chat._orb_expanded
    assert chat.chat_display.currentWidget() is chat.expanded_orb_page
    assert chat.core.parentWidget() is chat.expanded_orb_page
    assert not chat.text_input.isHidden()
    chat.core.double_clicked.emit()
    assert not chat._orb_expanded
    assert chat.chat_display.currentWidget() is chat.chat_scroll
    assert "A saved message" in chat.transcript.toPlainText()


def test_expanded_orb_has_no_square_image_corners(app):
    from PySide6.QtGui import QColor

    screens = StageOneScreens()
    screens.resize(1100, 740)
    screens.show()
    screens.select_screen("Conversation")
    chat = screens.conversation
    chat.core.set_reduced_motion(True)
    chat.core.double_clicked.emit()
    app.processEvents()
    image = chat.core.grab().toImage()
    background = QColor("#101010")
    assert image.pixelColor(2, 2) == background
    assert image.pixelColor(image.width() // 2, image.height() // 2) != background
    assert chat.core.width() <= 300
    screens.close()


def test_chat_keeps_speaker_turns_and_streams_assistant_incrementally(app):
    screens = StageOneScreens()
    chat = screens.conversation
    chat.append_message("User", "Hello")
    chat.append_assistant_chunk("Hi")
    chat.append_assistant_chunk(" there")
    assert "User:\nHello" in chat.transcript.toPlainText()
    assert "Virgo:\nHi there" in chat.transcript.toPlainText()
    assert len(chat._message_bubbles) == 2


def test_markdown_code_message_has_readable_code_and_copy_control(app):
    screens = StageOneScreens()
    chat = screens.conversation
    fence = chr(96) * 3
    chat.append_message("Virgo", f"Here is an example:\n\n{fence}python\nprint('hello')\n{fence}")
    bubble = chat._message_bubbles[-1]
    assert bubble.copy_button.isEnabled()
    assert bubble.findChild(QTextBrowser, "messageMarkdown") is not None
    assert bubble.findChild(QPlainTextEdit, "messageCode") is not None


def test_reduced_motion_setting_controls_the_asset_orb(app):
    screens = StageOneScreens()
    preferences = QSettings("Virgo AI", "Desktop")
    had_value = preferences.contains("reduced_motion")
    previous = preferences.value("reduced_motion", False, type=bool)
    try:
        screens.settings.reduced_motion.setChecked(not previous)
        assert screens.conversation.core._reduced is (not previous)
    finally:
        if had_value:
            preferences.setValue("reduced_motion", previous)
        else:
            preferences.remove("reduced_motion")


def test_muted_live_voice_never_displays_listening(app, tmp_path):
    from functools import partial

    from apps.desktop.controller import DesktopApplicationController
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    controller._voice_mode_enabled = True
    controller.live_voice.muted = True
    controller.screens.conversation.microphone.setChecked(False)
    try:
        controller._live_status("Listening")
        assert controller.screens.conversation.voice_state.text() == "Microphone muted"
        assert controller.screens.conversation.core._state == "idle"
    finally:
        window.close()
