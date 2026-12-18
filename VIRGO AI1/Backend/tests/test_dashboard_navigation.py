"""Presentation-only dashboard checks. No accounts, models or hardware needed."""

import pytest
from PySide6.QtWidgets import QScrollArea

from apps.desktop.windows.main_window import VirgoMainWindow


def _settle(app):
    for _ in range(4):
        app.processEvents()


@pytest.fixture()
def screens(app):
    window = VirgoMainWindow()
    window.resize(800, 540)
    window.show()
    _settle(app)
    try:
        yield window.shell_view.content
    finally:
        window.close()
        window.deleteLater()
        _settle(app)


def test_dashboard_switcher_reaches_every_screen_and_keeps_draft(screens, app):
    screens.conversation.text_input.setText("Continue this draft")
    destinations = set()
    for action in screens.switcher.actions():
        if action.isSeparator():
            continue
        action.trigger()
        _settle(app)
        destinations.add(screens.tabText(screens.currentIndex()))
        page = screens.stack.currentWidget()
        view = page.widget() if isinstance(page, QScrollArea) else page
        assert view.switch_view.isVisible()
    assert destinations == set(screens.SCREEN_NAMES)
    assert screens.conversation.text_input.text() == "Continue this draft"


def test_training_and_build_shortcuts_only_navigate(screens, app):
    learning = screens.learning
    scroll = screens.learning_scroll
    viewport = scroll.viewport()
    screens.conversation.nav_buttons["Training"][0].click()
    _settle(app)
    assert screens.currentWidget() is scroll
    assert viewport.rect().contains(learning.training_heading.mapTo(viewport, learning.training_heading.rect().center()))
    assert not learning.conversation_learning_consent.isChecked()
    screens.select_screen("Learning")
    learning.section_links["Self-build"].click()
    _settle(app)
    field = learning.self_build_instruction
    assert viewport.rect().contains(field.mapTo(viewport, field.rect().center()))
    assert not learning.self_build_auto_install.isChecked()
    assert not learning.self_build_prepare.isEnabled()


def test_home_quick_actions_adapt_without_losing_navigation(screens, app):
    chat = screens.conversation
    button, target = chat.quick_actions["Improve Virgo"]
    assert button.detail.isHidden()
    screens.window().resize(1320, 760)
    _settle(app)
    assert button.detail.isVisible()
    button.click()
    _settle(app)
    assert screens.tabText(screens.currentIndex()) == target
    assert screens.learning.section_links["SLM training"].isVisible()
