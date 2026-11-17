import json
import sys
import time
from pathlib import Path
from unittest.mock import Mock

from virgo.capabilities.tools import terminal


def _wait(job_id):
    for _ in range(100):
        result = terminal.execute("terminal_status", {"job_id": job_id})
        if not result["running"]:
            return result
        time.sleep(0.02)
    raise AssertionError("Terminal job did not finish")


def test_command_captures_exit_code():
    result = terminal._start([sys.executable, "-c", "print('receipt probe')"], None, 5)
    finished = _wait(result["job_id"])
    assert finished["ok"] and finished["exit_code"] == 0
    assert "receipt probe" in finished["stdout"]


def test_install_receipt_and_admin_handoff(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    winget = tmp_path / "winget.exe"
    winget.write_bytes(b"test executable")
    monkeypatch.setattr(terminal, "_sync_windows_path", Mock())
    result = terminal._start(
        [sys.executable, "-c", "import sys; print('Administrator required'); sys.exit(5)"],
        None, 5, True, "Example.Tool", str(winget), installer_sha256="a" * 64,
    )
    finished = _wait(result["job_id"])
    assert finished["administrator_required"]
    assert finished["elevation_pending"]
    assert terminal.pending_elevations()
    receipt = json.loads(Path(finished["receipt_path"]).read_text(encoding="utf-8"))
    assert receipt["package_id"] == "Example.Tool"
    assert receipt["exit_code"] == 5
    assert receipt["installer_sha256"] == "a" * 64
    assert len(receipt["winget_executable_sha256"]) == 64
    assert "Administrator required" in Path(receipt["stdout_log"]).read_text(encoding="utf-8")
    assert terminal.deny_elevation(result["job_id"])["elevation_pending"] is False


def test_successful_install_refreshes_path_and_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    winget = tmp_path / "winget.exe"
    winget.write_bytes(b"test executable")
    refresh = Mock()
    monkeypatch.setattr(terminal, "_sync_windows_path", refresh)
    result = terminal._start([sys.executable, "-c", "print('installed')"], None, 5,
                             True, "Example.Tool", str(winget))
    finished = _wait(result["job_id"])
    assert finished["ok"] and finished["path_refreshed"]
    refresh.assert_called_once()
    assert Path(finished["receipt_path"]).is_file()


def test_package_id_rejects_shell_syntax():
    assert not terminal.execute("install_software", {"package_id": "Safe.Tool;whoami"})["ok"]


def test_installer_hash_parsed_from_winget_show(monkeypatch):
    output = "Installer SHA256: " + "b" * 64
    monkeypatch.setattr(terminal.subprocess, "run",
                        Mock(return_value=Mock(returncode=0, stdout=output)))
    assert terminal._installer_hash("winget.exe", "Example.Tool") == "b" * 64


def test_elevation_needs_pending_user_approval(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    job_id = "approval-test"
    winget = tmp_path / "winget.exe"
    winget.write_bytes(b"test executable")
    with terminal._lock:
        terminal._jobs[job_id] = {
            "job_id": job_id, "elevation_pending": True, "package_id": "Example.Tool",
            "winget_path": str(winget), "working_directory": str(tmp_path),
        }
    start = Mock(return_value={"ok": False, "running": True, "job_id": "elevated-job"})
    monkeypatch.setattr(terminal, "_start", start)
    assert terminal.approve_elevation(job_id)["job_id"] == "elevated-job"
    assert not terminal._jobs[job_id]["elevation_pending"]
    argv = start.call_args.args[0]
    assert argv[:4] == ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command"]
    assert "-Verb RunAs" in argv[4]
    assert not terminal.approve_elevation(job_id)["ok"]
