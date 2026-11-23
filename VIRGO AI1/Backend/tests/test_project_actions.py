import zipfile
import json
import shutil
import time

import pytest

from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action


def test_extract_and_package_project(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path / "state"))
    source = tmp_path / "site.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("site/index.html", "<h1>Hello</h1>")
        archive.writestr("site/.env", "SECRET=test")
    assert any(item["name"] == "project_extract" for item in DECLARATIONS)
    extracted = execute_action("project_extract", {"path": str(source)})
    assert extracted["ok"]
    output = execute_action("project_package", {"path": extracted["project_root"]})
    assert output["ok"]
    with zipfile.ZipFile(output["zip_path"]) as archive:
        assert archive.namelist() == ["site/index.html"]


def test_zip_path_traversal_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path / "state"))
    source = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("../escape.txt", "bad")
    result = execute_action("project_extract", {"path": str(source)})
    assert not result["ok"]
    assert not (tmp_path / "escape.txt").exists()


def test_project_extract_build_verify_package(tmp_path, monkeypatch):
    if not shutil.which("npm.cmd"):
        pytest.skip("npm is unavailable")
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path / "state"))
    source = tmp_path / "website.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("package.json", json.dumps({"scripts": {"build": "node build.js"}}))
        archive.writestr("build.js", "require('fs').mkdirSync('dist'); require('fs').writeFileSync('dist/index.html', '<h1>Ready</h1>');")
    extracted = execute_action("project_extract", {"path": str(source)})
    assert extracted["ok"]
    project_root = extracted["project_root"]
    started = execute_action("run_command", {"command": "npm.cmd run build", "working_directory": project_root})
    assert started["running"] and started["job_id"], started
    result = started
    for _ in range(100):
        result = execute_action("terminal_status", {"job_id": started["job_id"]})
        if not result["running"]:
            break
        time.sleep(0.1)
    assert result["ok"] and result["exit_code"] == 0, result
    packaged = execute_action("project_package", {"path": project_root})
    assert packaged["ok"]
    with zipfile.ZipFile(packaged["zip_path"]) as archive:
        assert archive.read("dist/index.html") == b"<h1>Ready</h1>"



def test_git_status_captures_read_only_repository_output(tmp_path):
    import subprocess
    import shutil
    from virgo.capabilities.tools import terminal

    if not shutil.which("git"):
        pytest.skip("git is unavailable")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "change.txt").write_text("local change", encoding="utf-8")
    result = terminal.run_git_status(str(tmp_path))
    assert result["exit_code"] == 0
    assert "change.txt" in result["stdout"]
    assert result["working_directory"] == str(tmp_path.resolve())


def test_visible_terminal_only_accepts_fixed_status_command(tmp_path, monkeypatch):
    from virgo.capabilities.tools import terminal
    (tmp_path / ".git").mkdir()
    assert not terminal.open_visible_terminal(str(tmp_path), "git status; whoami")["ok"]
    monkeypatch.setattr(terminal.os, "name", "nt")
    monkeypatch.setattr(terminal.shutil, "which", lambda _: "wt.exe")
    launched = []
    monkeypatch.setattr(terminal.subprocess, "Popen", lambda argv, **kwargs: launched.append((argv, kwargs)) or type("P", (), {"pid": 5})())
    result = terminal.open_visible_terminal(str(tmp_path), "git status")
    assert result["ok"] and result["visible"]
    assert launched[0][0][-3:] == ["powershell.exe", "-NoExit", "-Command", "git status"][-3:]
    assert launched[0][1]["shell"] is False
