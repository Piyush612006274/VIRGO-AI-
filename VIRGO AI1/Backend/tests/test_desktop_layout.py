"""Offscreen desktop checks. No providers, network, accounts or audio devices."""

from PySide6.QtCore import QMimeData, QPoint
from PySide6.QtWidgets import QPushButton
import pytest

from apps.desktop.windows.main_window import VirgoMainWindow


def settle(app):
    for _ in range(4):
        app.processEvents()


@pytest.fixture
def shell(app):
    window = VirgoMainWindow()
    window.resize(800, 540)
    window.show()
    settle(app)
    try:
        yield window.shell_view
    finally:
        window.close()
        window.deleteLater()
        settle(app)


def test_compact_chat_exposes_recording_status_and_resizes_toolbar(shell, app):
    screens = shell.content
    chat = screens.conversation
    screens.select_screen("Conversation")
    chat.dictate.setText("Stop dictation")
    chat.voice_state.setText("Recording dictation")
    settle(app)
    assert chat.chat_status.isVisible()
    assert chat.chat_status.text() == "Recording dictation"
    assert chat.stop.y() > chat.microphone.geometry().bottom()
    assert chat.dictate.width() > chat.attach.width()
    for button in (chat.microphone, chat.end_voice, chat.dictate, chat.send):
        assert button.isVisible() and button.parentWidget().rect().contains(button.geometry())
    shell.window().resize(1380, 760)
    chat.voice_state.setText("Ready")
    settle(app)
    assert not chat.chat_status.isVisible()
    assert chat.stop.y() == chat.microphone.y()
    panel = chat.findChild(QPushButton, "panelToggle")
    panel.click()
    assert screens.tabText(screens.currentIndex()) == "Home"
    panel.click()
    assert screens.tabText(screens.currentIndex()) == "Conversation"


def test_workspace_orb_does_not_leave_black_rectangle_or_cover_settings(shell, app):
    screens = shell.content
    chat = screens.conversation
    screens.select_screen("Conversation")
    chat._set_workspace_active(True)
    settle(app)
    panel = chat.floating_assistant
    assert panel.isVisible()
    assert panel.grab().toImage().pixelColor(1, 1).alpha() == 0
    image = shell.grab().toImage()
    corner = chat.orb_slot.mapTo(shell, QPoint(2, 2))
    outside = chat.orb_slot.mapTo(shell, QPoint(-2, 2))
    assert image.pixelColor(corner) == image.pixelColor(outside)
    chat.collapse.click()
    assert chat.sidebar.isHidden()
    chat.model_label.click()
    settle(app)
    assert screens.currentWidget() is chat
    assert chat.model_menu.isVisible()
    assert [a.text() for a in chat.model_menu.actions()] == ["Virgo Native", "Gemini"]
    chat.model_menu.close()
    screens.select_screen("Settings")
    settle(app)
    assert screens.currentWidget() is screens.settings
    assert not chat.sidebar.isHidden()
    assert not panel.isVisible()
    scroll = screens.stack.currentWidget()
    scroll.ensureWidgetVisible(screens.settings.share_activity)
    settle(app)
    checkbox = screens.settings.share_activity
    point = checkbox.mapTo(scroll.viewport(), checkbox.rect().center())
    assert scroll.viewport().rect().contains(point)


def test_long_history_pages_keep_all_text_and_message_order(shell, app, monkeypatch):
    chat = shell.content.conversation
    history = "\n\n".join(f"User:\nMessage {index}" for index in range(65))
    chat.transcript.setPlainText(history)
    settle(app)
    assert len(chat._message_bubbles) == 30
    assert chat._message_bubbles[0].text == "Message 35"
    chat._earlier_button.click()
    settle(app)
    assert len(chat._message_bubbles) == 60
    assert chat._message_bubbles[0].text == "Message 5"
    from unittest.mock import Mock
    from apps.desktop.views import stage_one
    clipboard = Mock()
    monkeypatch.setattr(stage_one.QApplication, "clipboard", lambda: clipboard)
    chat._copy_chat()
    clipboard.setText.assert_called_once_with(history)
    chat._earlier_button.click()
    settle(app)
    assert chat._earlier_button is None
    assert [b.text for b in chat._message_bubbles] == [f"Message {i}" for i in range(65)]
    chat.transcript.clear()
    assert not chat._message_bubbles and not chat._earlier_messages


def test_tools_menu_preserves_draft_and_reaches_training_without_consent(shell, app):
    screens = shell.content
    chat = screens.conversation
    actions = {action.text(): action for action in chat.nav_buttons["Tools"][0].menu().actions()}
    chat.text_input.setText("local language models")
    for _ in range(2):
        actions["Search the web"].trigger()
    assert chat.text_input.text() == "Search web for local language models"
    actions["Local SLM training"].trigger()
    settle(app)
    assert screens.currentWidget() is screens.learning_scroll
    consent = screens.learning.conversation_learning_consent
    assert not consent.isChecked()
    viewport = screens.learning_scroll.viewport()
    assert viewport.rect().contains(consent.mapTo(viewport, consent.rect().center()))


def test_paste_cards_keep_individual_removal_controls_reachable(shell, app):
    chat = shell.content.conversation
    shell.content.select_screen("Conversation")
    mime = QMimeData()
    for i in range(4):
        mime.setText(str(i) * 1100)
        chat.text_input.insertFromMimeData(mime)
    settle(app)
    panel = chat.pasted_text_frame
    assert panel.isVisible() and panel.height() > 0
    assert panel.verticalScrollBar().maximum() > 0
    assert panel.horizontalScrollBar().maximum() == 0
    fourth = chat.pasted_text_layout.itemAt(3).widget()
    panel.ensureWidgetVisible(fourth)
    assert panel.viewport().rect().contains(fourth.mapTo(panel.viewport(), fourth.rect().center()))
    fourth.click()
    settle(app)
    assert "3" not in chat.text_input.text()
    assert chat.pasted_text_layout.itemAt(2).widget().isVisibleTo(panel)
