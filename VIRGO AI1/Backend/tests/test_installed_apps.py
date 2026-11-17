from unittest.mock import Mock
from virgo.capabilities.tools import installed_apps as apps
from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action


def test_new_app_is_discovered_without_allowlist(monkeypatch):
    monkeypatch.setattr(apps.shutil, "which", lambda name: None)
    monkeypatch.setattr(apps, "_registry_apps", lambda: iter([]))
    monkeypatch.setattr(
        apps,
        "_shortcuts",
        lambda: iter(
            [
                {
                    "name": "My New Editor",
                    "path": "C:/Start/My New Editor.lnk",
                    "kind": "shortcut",
                }
            ]
        ),
    )
    launch = Mock()
    monkeypatch.setattr(apps.os, "startfile", launch)
    assert execute_action("open_app", {"app": "My New Editor"})["ok"]
    launch.assert_called_once_with("C:/Start/My New Editor.lnk")


def test_ambiguous_app_does_not_launch_arbitrary_target(monkeypatch):
    monkeypatch.setattr(
        apps,
        "find_apps",
        lambda query: [
            {"name": "Editor Alpha", "path": "a.exe", "kind": "exe"},
            {"name": "Editor Beta", "path": "b.exe", "kind": "exe"},
        ],
    )
    result = apps.launch_app("Editor")
    assert not result["ok"] and len(result["matches"]) == 2


def test_app_tool_accepts_names_beyond_examples():
    declaration = next(item for item in DECLARATIONS if item["name"] == "open_app")
    assert "enum" not in declaration["parameters"]["properties"]["app"]


def test_shell_text_is_not_an_app():
    assert not apps.find_apps("brave.exe & powershell.exe")


def test_store_app_without_shortcut_can_launch(monkeypatch):
    monkeypatch.setattr(apps.shutil, "which", lambda name: None)
    monkeypatch.setattr(apps, "_registry_apps", lambda: iter([]))
    monkeypatch.setattr(apps, "_shortcuts", lambda: iter([]))
    monkeypatch.setattr(
        apps,
        "_store_apps",
        lambda: [
            {"name": "Sample Store App", "path": "Sample_123!App", "kind": "app_id"}
        ],
    )
    launch = Mock()
    monkeypatch.setattr(apps.os, "startfile", launch)
    assert apps.launch_app("Sample Store App")["ok"]
    launch.assert_called_once_with("shell:AppsFolder\\Sample_123!App")
