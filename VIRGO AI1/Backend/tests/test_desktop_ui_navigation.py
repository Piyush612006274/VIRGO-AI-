from apps.desktop.views.stage_one import StageOneScreens
from apps.desktop.widgets.reference_orb import ReferenceOrbWidget
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QPlainTextEdit, QTextBrowser, QWidget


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


def test_user_activity_review_is_inside_virgo_dashboard_without_owner_login(app, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    screens = StageOneScreens()
    assert not screens.conversation.nav_buttons["Users"][0].isHidden()
    assert not hasattr(screens.users, "owner_sign_in")
    assert screens.users.include_in_slm.text() == "Need to SLM"
    assert screens.users.exclude_from_slm.text() == "Don't need to SLM"


def test_desktop_uses_original_state_driven_orb_assets(app):
    screens = StageOneScreens()
    assert isinstance(screens.conversation.core, ReferenceOrbWidget)
    screens.conversation.set_voice_state("thinking")
    assert screens.conversation.core.mode == "thinking"
    screens.conversation.set_voice_state("idle")
    assert screens.conversation.voice_state.text() == "Ready"


def test_floating_orb_double_click_focuses_quick_prompt(app):
    screens = StageOneScreens()
    screens.select_screen("Conversation")
    chat = screens.conversation
    chat.append_message("User", "A saved message")
    chat.core.double_clicked.emit()
    assert not chat._orb_expanded
    assert chat.floating_assistant.input.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert chat.floating_assistant.isVisible()
    assert chat.core.parentWidget() is chat.floating_assistant
    assert "A saved message" in chat.transcript.toPlainText()


def test_expanded_orb_has_no_square_image_corners(app):
    screens = StageOneScreens()
    screens.resize(1100, 740)
    screens.show()
    screens.select_screen("Conversation")
    chat = screens.conversation
    chat.core.set_reduced_motion(True)
    chat.core.double_clicked.emit()
    app.processEvents()
    image = chat.core.grab().toImage()
    assert image.pixelColor(2, 2).alpha() == 0
    assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255
    assert chat.core.width() <= 300
    screens.close()


def test_chat_layout_keeps_floating_orb_within_virtual_screen(app):
    from apps.desktop.views.shell_view import ShellView

    shell = ShellView()
    shell.resize(1440, 800)
    shell.show()
    shell.content.select_screen("Conversation")
    chat = shell.content.conversation
    chat.core.set_reduced_motion(True)
    for _ in range(25):
        chat.append_message("User", "You are a female.")
        chat.append_message("Virgo", "Main aapki madad kar sakti hoon.")
    for _ in range(5):
        app.processEvents()
    chat.scroll_to_bottom()
    chat.chat_scroll.verticalScrollBar().setValue(0)
    app.processEvents()
    app.processEvents()

    body = chat._message_bubbles[0].content.itemAt(0).widget()
    assert body.document().firstBlock().layout().lineCount() == 1
    assert chat.jump_to_latest.isVisible()
    assert chat.jump_to_latest.width() < 200
    assert chat.jump_to_latest.y() > chat.chat_display.geometry().bottom()
    assert chat.floating_assistant.isWindow()
    assert chat.floating_assistant.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    screen_area = app.primaryScreen().virtualGeometry()
    assert screen_area.intersects(chat.floating_assistant.geometry())
    assert chat.core.grab().toImage().pixelColor(0, 0).alpha() == 0
    assert chat.floating_assistant.grab().toImage().pixelColor(0, 0).alpha() == 0
    assert chat.floating_assistant.isVisible()
    chat.jump_to_latest.click()
    assert not chat.jump_to_latest.isVisible()
    shell.close()


def test_floating_prompt_submits_multiline_text_without_opening_chat(app):
    screens = StageOneScreens()
    chat = screens.conversation
    submitted = []
    chat.quick_message_requested.connect(submitted.append)
    chat.floating_assistant.set_chat_enabled(True)
    long_prompt = "Inspect the repository thoroughly.\nExplain the architecture."
    chat.floating_assistant.input.setPlainText(long_prompt)
    chat.floating_assistant.input.submitted.emit()

    assert submitted == [long_prompt]
    assert chat.floating_assistant.input.toPlainText() == ""
    assert chat.floating_assistant.isVisible()


def test_floating_reply_preview_survives_busy_state_finishing(app):
    screens = StageOneScreens()
    panel = screens.conversation.floating_assistant
    panel.set_chat_enabled(True)
    panel.set_busy(True)
    panel.show_reply("The project has 12 Python modules.")
    panel.set_busy(False)

    assert panel.preview.text() == "The project has 12 Python modules."


def test_orb_click_switches_controls_and_edit_returns_to_prompt(app):
    from PySide6.QtCore import QPoint

    screens = StageOneScreens()
    chat = screens.conversation
    panel = chat.floating_assistant
    orb = chat.core
    mic_requests = []
    speaker_requests = []
    panel.microphone_requested.connect(mic_requests.append)
    panel.speaker_mute_requested.connect(speaker_requests.append)

    # The orb is a child widget in both floating layouts. Translucent top-level
    # flags on that child create a black rectangle behind it on Windows.
    assert not orb.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert not orb.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    assert panel._desktop_mode == "controls"
    assert panel.control_surface.isVisible()
    assert chat.core.parentWidget() is panel.control_surface
    assert not orb.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert not orb.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    app.processEvents()
    image = panel.grab().toImage()
    orb_origin = orb.mapTo(panel, QPoint(0, 0))
    orb_corner = image.pixelColor(orb_origin.x() + 1, orb_origin.y() + 1)
    adjacent_surface = image.pixelColor(orb_origin.x() - 2, orb_origin.y() + 1)
    assert orb_corner == adjacent_surface
    assert orb_corner.alpha() > 200

    panel.control_mic_button.click()
    panel.speaker_button.click()
    assert mic_requests == [True]
    assert speaker_requests == [True]

    panel.edit_button.click()
    assert panel._desktop_mode == "prompt"
    assert panel.surface.isVisible()
    assert chat.core.parentWidget() is panel

    chat.core.clicked.emit()
    assert panel._desktop_mode == "controls"
    assert panel.control_surface.isVisible()
    assert chat.core.parentWidget() is panel.control_surface


def test_desktop_controls_show_a_running_activity_chip(app):
    from PySide6.QtCore import QPoint

    screens = StageOneScreens()
    panel = screens.conversation.floating_assistant

    panel.set_busy(True)
    panel.set_desktop_mode("controls")

    assert not panel.control_stack.isHidden()
    assert not panel.activity_chip.isHidden()
    assert panel.activity_label.text() == "Running command"
    assert panel.control_surface.width() == 224
    assert panel.activity_chip.width() == 276
    app.processEvents()
    chip_corner = panel.activity_chip.mapTo(panel, QPoint(1, 1))
    assert panel.grab().toImage().pixelColor(chip_corner).alpha() == 0

    panel.set_busy(False)
    assert panel.activity_chip.isHidden()


def test_floating_controls_do_not_auto_switch_to_chat_mode(app):
    screens = StageOneScreens()
    chat = screens.conversation
    panel = chat.floating_assistant

    assert panel._desktop_mode == "controls"
    chat._set_workspace_active(False)
    app.processEvents()
    assert panel._desktop_mode == "controls"
    assert panel.control_surface.isVisible()
    assert panel.surface.isHidden()

    # Switching pages or losing focus must keep the user in controls mode.
    screens.select_screen("Projects")
    chat._sync_workspace_active_from_focus(active_window=QWidget())
    app.processEvents()
    assert panel._desktop_mode == "controls"
    assert panel.control_surface.isVisible()
    assert panel.surface.isHidden()


def test_workspace_overlay_focus_does_not_switch_to_desktop_mode(app):
    screens = StageOneScreens()
    chat = screens.conversation
    panel = chat.floating_assistant

    chat.body.setCurrentIndex(1)
    chat._set_workspace_active(True)
    chat._sync_workspace_active_from_focus(active_window=panel)

    assert chat._workspace_active
    assert panel._mode == "workspace"
    assert panel.surface.isHidden()
    assert panel.control_stack.isHidden()

    other_window = QWidget()
    chat._sync_workspace_active_from_focus(active_window=other_window)
    assert not chat._workspace_active
    assert panel._mode == "desktop"
    assert panel._desktop_mode == "controls"
    assert not panel.control_stack.isHidden()
    assert panel.surface.isHidden()


def test_floating_orb_remains_available_when_workspace_page_changes(app):
    screens = StageOneScreens()
    chat = screens.conversation
    screens.select_screen("Projects")
    assert chat.floating_assistant.isVisible()
    assert chat.floating_assistant.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert chat.floating_assistant.isAncestorOf(chat.core)
    assert chat.floating_assistant._desktop_mode == "controls"


def test_orb_returns_to_workspace_slot_and_uses_compact_desktop_bar(app):
    screens = StageOneScreens()
    chat = screens.conversation
    panel = chat.floating_assistant

    chat._set_workspace_active(True)
    assert chat.core.parentWidget() is chat.home_orb_layout.parentWidget()
    assert not panel.isVisible()

    chat.body.setCurrentIndex(1)
    app.processEvents()
    workspace_position = panel.pos()
    assert panel._mode == "workspace"
    assert not panel.surface.isVisible()

    chat._set_workspace_active(False)
    app.processEvents()
    assert panel._mode == "desktop"
    assert panel._desktop_mode == "controls"
    assert panel.control_surface.isVisible()
    assert chat.core.width() == 48

    panel.edit_button.click()
    app.processEvents()
    assert panel._desktop_mode == "prompt"
    assert panel.surface.isVisible()
    assert panel.width() == 390
    assert chat.core.width() == 56

    chat._set_workspace_active(False)
    app.processEvents()
    assert panel._desktop_mode == "prompt"

    chat._set_workspace_active(True)
    app.processEvents()
    assert panel._mode == "workspace"
    assert panel.pos() == workspace_position
    assert not panel.surface.isVisible()


def test_floating_prompt_routes_through_the_existing_chat_controller(app, tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_LLM_MODE", "legacy")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    from functools import partial

    from apps.desktop.controller import DesktopApplicationController
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    chat = controller.screens.conversation
    sent = []
    controller.send_text = lambda: sent.append(chat.text_input.text())
    chat.floating_assistant.set_chat_enabled(True)
    prompt = "Inspect this large project.\nExplain how its modules fit together."
    chat.floating_assistant.input.setPlainText(prompt)
    chat.floating_assistant.submit()

    assert sent == [prompt]
    assert chat.text_input.text() == prompt

    panel = chat.floating_assistant
    panel.set_desktop_mode("controls")
    starts = []
    monkeypatch.setattr(controller, "_start_live", lambda: starts.append(True))
    panel.control_mic_button.click()
    assert starts == [True]
    assert chat.microphone.isChecked()
    assert not controller.live_voice.muted
    panel.speaker_button.click()
    assert controller._speaker_muted
    assert controller.live_voice.speaker_muted
    panel.speaker_button.click()
    assert not controller._speaker_muted
    assert not controller.live_voice.speaker_muted
    window.close()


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
