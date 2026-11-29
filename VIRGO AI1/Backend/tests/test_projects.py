from pathlib import Path

from virgo.application.sessions.projects import ProjectStore


def test_project_groups_chats_and_supplies_instructions(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects.sqlite3")
    first = store.create("Research")
    second = store.create("Build")
    store.set_instructions(first, "Answer with cited sources.")
    store.add_session(first, "chat-1")
    assert store.context_for_session("chat-1") == (
        "Research", "Answer with cited sources."
    )
    store.add_session(second, "chat-1")
    assert store.sessions(first) == []
    assert store.sessions(second) == ["chat-1"]
    store.remove_session("chat-1")
    assert store.context_for_session("chat-1") is None


def test_project_names_are_unique_and_instructions_bounded(tmp_path: Path) -> None:
    import sqlite3

    import pytest

    store = ProjectStore(tmp_path / "projects.sqlite3")
    project_id = store.create("Research")
    with pytest.raises(sqlite3.IntegrityError):
        store.create("research")
    with pytest.raises(ValueError):
        store.set_instructions(project_id, "x" * 4001)


def test_desktop_project_navigation_and_voice_command(app, tmp_path: Path) -> None:
    from functools import partial

    from apps.desktop.controller import DesktopApplicationController
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path / "data"),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    try:
        controller = window.controller
        assert controller._route_navigation_request("Create project Product Design")
        assert controller.screens.tabText(controller.screens.currentIndex()) == "Projects"
        assert controller.screens.projects.projects.currentItem().text() == "Product Design"
        assert controller._route_navigation_request("open settings")
        assert controller.screens.tabText(controller.screens.currentIndex()) == "Settings"
    finally:
        window.close()
