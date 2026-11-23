from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action
from virgo.capabilities.tools.task_actions import resume_context


def test_task_progress_survives_store_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    assert any(item["name"] == "task_start" for item in DECLARATIONS)
    started = execute_action("task_start", {"title": "Build portfolio", "objective": "Create and test site"})
    assert started["ok"]
    task_id = started["task"]["task_id"]
    updated = execute_action("task_update", {"task_id": task_id, "step": "Run build", "status": "waiting", "blocker": "Need domain access"})
    assert updated["ok"] and "Need domain access" in resume_context()
    assert execute_action("task_list", {})["tasks"][0]["task_id"] == task_id
    assert not execute_action("task_complete", {"task_id": task_id, "evidence": "Build passed"})["ok"]
    artifact = tmp_path / "site.zip"
    artifact.write_bytes(b"zip")
    assert execute_action("task_verify", {"task_id": task_id, "source": "file_exists", "target": str(artifact)})["ok"]
    completed = execute_action("task_complete", {"task_id": task_id, "evidence": "Build passed"})
    assert completed["task"]["status"] == "complete"
    assert not resume_context()


def test_new_task_preserves_previous_task(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    first = execute_action("task_start", {"title": "First", "objective": "Do first task"})
    second = execute_action("task_start", {"title": "Second", "objective": "Do second task"})
    tasks = execute_action("task_list", {})["tasks"]
    assert [item["status"] for item in tasks] == ["waiting", "active"]
    assert second["task"]["task_id"] != first["task"]["task_id"]
    assert execute_action("task_stop", {"task_id": second["task"]["task_id"]})["task"]["status"] == "stopped"
