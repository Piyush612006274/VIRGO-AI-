from unittest.mock import Mock
from virgo.capabilities.tools.desktop_actions import execute_action


def test_edge_search_preserves_browser_and_escapes_query(monkeypatch):
    launch = Mock(return_value={"ok": True, "browser": "edge"})
    monkeypatch.setattr("virgo.capabilities.browser.interactive.perform", launch)
    result = execute_action("search_web", {"query": "ChatGPT & AI", "browser": "edge"})
    assert result["ok"] and result["browser"] == "edge"
    launch.assert_called_once_with("search_web", {"query": "ChatGPT & AI", "browser": "edge"})


def test_invalid_browser_is_not_a_command():
    assert not execute_action("search_web", {"query": "hello", "browser": "cmd.exe"})["ok"]


def test_verification_page_is_not_success():
    from virgo.capabilities.browser.interactive import _snapshot
    assert not _snapshot(Mock(url="https://www.google.com/sorry/index"))["ok"]


def test_action_examples_are_candidates_not_training(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr("virgo.capabilities.browser.interactive.perform", Mock(return_value={"ok": True}))
    execute_action("browser_fill", {"label": "Search", "text": "private field value"}, "Search field mein likho")
    record = json.loads((tmp_path / "learning/action_candidates.jsonl").read_text(encoding="utf-8"))
    assert record["instruction"] == ""
    assert record["review_status"] == "candidate"
    assert record["training_status"] == "not_trained"
    assert "private field value" not in str(record)
