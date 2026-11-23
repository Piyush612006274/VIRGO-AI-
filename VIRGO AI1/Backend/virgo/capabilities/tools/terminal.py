"""Cancellable terminal commands and exact winget installs."""
import os
import base64
import hashlib
import json
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

_jobs = {}
_lock = threading.RLock()


def _receipts_dir():
    return Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "receipts"


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _installer_hash(winget, package):
    """Read WinGet's selected installer SHA256 from its manifest preview."""
    try:
        result = subprocess.run(
            [winget, "show", "--id", package, "--exact", "--source", "winget",
             "--accept-source-agreements", "--disable-interactivity"],
            capture_output=True, text=True, errors="replace", timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    match = re.search(r"Installer SHA256:\s*([0-9a-fA-F]{64})\b", result.stdout)
    return match.group(1).lower() if match else None


def _write_receipt(job, stdout, stderr):
    folder = _receipts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / f"{job['job_id']}.log"
    log.write_text(stdout + ("\n" if stdout and stderr else "") + stderr, encoding="utf-8")
    try:
        winget_hash = _sha256(job["winget_path"])
    except OSError:
        winget_hash = None
    receipt = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "job_id": job["job_id"], "package_id": job["package_id"],
        "exit_code": job["exit_code"], "timed_out": job["timed_out"],
        "cancelled": job["cancelled"], "elevated": job.get("elevated", False),
        "installer_sha256": job.get("installer_sha256"),
        "installer_hash_note": ("Selected WinGet manifest hash; WinGet verifies downloads before install"
                                if job.get("installer_sha256") else
                                "Selected installer hash was unavailable from winget show"),
        "winget_executable_sha256": winget_hash,
        "stdout_log": str(log.resolve()),
    }
    path = folder / f"{job['job_id']}.json"
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    job["receipt_path"] = str(path.resolve())


def _sync_windows_path():
    """Refresh process PATH from machine/user registry after a successful install."""
    if os.name != "nt":
        return
    import ctypes
    import winreg
    paths = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, r"Environment")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, _ = winreg.QueryValueEx(handle, "Path")
                paths.extend(os.path.expandvars(value).split(os.pathsep))
        except OSError:
            continue
    paths.extend(os.environ.get("PATH", "").split(os.pathsep))
    unique = dict.fromkeys(part.strip() for part in paths if part.strip())
    os.environ["PATH"] = os.pathsep.join(unique)
    try:
        result = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0,
                                                 "Environment", 0x0002, 1000,
                                                 ctypes.byref(result))
    except (AttributeError, OSError):
        pass


def _snapshot(job_id):
    with _lock:
        job = _jobs.get(job_id)
        return {k: v for k, v in job.items() if k != "process"} if job else {"ok": False, "message": "Unknown job ID."}


def _stop(process):
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if process.poll() is None:
            process.kill()


def _finish(job_id, process, timeout):
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _stop(process)
        stdout, stderr = process.communicate()
    with _lock:
        job = _jobs[job_id]
        job.update(stdout=stdout[-20000:], stderr=stderr[-20000:], exit_code=process.returncode,
                   timed_out=timed_out, running=False,
                   ok=process.returncode == 0 and not timed_out and not job["cancelled"])
        output = (stdout + stderr).lower()
        job["administrator_required"] = (job["install"] and not job["ok"]
                                        and not job.get("elevated")
                                        and any(x in output for x in
                                                ("administrator", "elevation", "access is denied", "0x80070005")))
        if timed_out:
            job["message"] = "Command timed out and was stopped."
        elif job["cancelled"]:
            job["message"] = "Command was cancelled."
        elif job["install"] and not job["ok"]:
            job["message"] = "Installation failed; administrator privileges may be required." if job["administrator_required"] else "Installation failed; inspect output and exit code."
        if job["install"]:
            if job["ok"]:
                try:
                    _sync_windows_path()
                    job["path_refreshed"] = True
                except (OSError, ValueError):
                    job["path_refreshed"] = False
            try:
                _write_receipt(job, stdout, stderr)
            except OSError as error:
                job["receipt_error"] = str(error)
            if job["administrator_required"] and not job["cancelled"]:
                job["elevation_pending"] = True
                job["message"] = ("Administrator approval required. Virgo is waiting for "
                                  "your approval in the desktop app before opening Windows UAC.")
        job.pop("process", None)


def _start(argv, cwd, timeout, install=False, package_id=None, winget_path=None,
           elevated=False, installer_sha256=None):
    try:
        timeout = int(timeout)
        if not 1 <= timeout <= 3600:
            raise ValueError("Timeout must be 1 to 3600 seconds")
        directory = Path(cwd or Path.cwd()).expanduser().resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("Working directory is not a directory")
        process = subprocess.Popen(argv, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, ValueError) as error:
        return {"ok": False, "running": False, "exit_code": None, "stdout": "", "stderr": str(error), "message": "Command could not start."}
    job_id = uuid.uuid4().hex
    with _lock:
        _jobs[job_id] = {"job_id": job_id, "ok": False, "running": True, "cancelled": False,
                         "timed_out": False, "exit_code": None, "stdout": "", "stderr": "",
                         "working_directory": str(directory), "administrator_required": False,
                         "install": install, "package_id": package_id,
                         "winget_path": winget_path, "elevated": elevated,
                         "installer_sha256": installer_sha256,
                         "elevation_pending": False, "process": process}
    threading.Thread(target=_finish, args=(job_id, process, timeout), daemon=True).start()
    return _snapshot(job_id)


def pending_elevations():
    """Called by the local desktop UI, never exposed as a model tool."""
    with _lock:
        return [{"job_id": job_id, "package_id": job["package_id"]}
                for job_id, job in _jobs.items() if job.get("elevation_pending")]


def deny_elevation(job_id):
    with _lock:
        job = _jobs.get(job_id)
        if not job or not job.get("elevation_pending"):
            return {"ok": False, "message": "No pending elevation request."}
        job["elevation_pending"] = False
        job["message"] = "Administrator elevation was declined by the user."
        return _snapshot(job_id)


def approve_elevation(job_id):
    """Launch exact approved winget ID through Windows UAC from a local UI click."""
    with _lock:
        job = _jobs.get(job_id)
        if not job or not job.get("elevation_pending"):
            return {"ok": False, "message": "No pending elevation request."}
        job["elevation_pending"] = False
        package = job["package_id"]
        winget = job["winget_path"]
        cwd = job["working_directory"]
        installer_sha256 = job.get("installer_sha256")
    folder = _receipts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    log = folder / f"{token}.elevated.log"
    status = folder / f"{token}.exitcode"
    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"
    script = (f"& {quote(winget)} install --id {quote(package)} --exact --source winget "
              "--accept-package-agreements --accept-source-agreements "
              f"--disable-interactivity *>&1 | Out-File -LiteralPath {quote(log)} -Encoding utf8; "
              f"$code=$LASTEXITCODE; Set-Content -LiteralPath {quote(status)} -Value $code; exit $code")
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    command = ("try { $p=Start-Process -FilePath powershell.exe "
               f"-ArgumentList '-NoProfile -NonInteractive -EncodedCommand {encoded}' "
               "-Verb RunAs -Wait -PassThru -ErrorAction Stop; "
               f"if (Test-Path -LiteralPath {quote(log)}) {{ Get-Content -LiteralPath {quote(log)} }}; "
               f"if (Test-Path -LiteralPath {quote(status)}) {{ exit [int](Get-Content -LiteralPath {quote(status)}) }}; "
               "exit $p.ExitCode } catch { Write-Error $_; exit 1 }")
    return _start(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                  cwd, 1800, True, package, winget, elevated=True,
                  installer_sha256=installer_sha256)


def _wait_for_job(job_id, timeout=32):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = _snapshot(job_id)
        if not result.get("running"):
            return result
        time.sleep(0.05)
    return {"ok": False, "job_id": job_id, "running": True,
            "message": "Status command is still running. Poll terminal_status."}


def run_git_status(workspace):
    """Run a fixed, read-only Git status and capture its result."""
    if not workspace:
        return {"ok": False, "message": "Provide the open workspace path."}
    try:
        directory = Path(workspace).expanduser().resolve(strict=True)
    except OSError:
        return {"ok": False, "message": "Workspace path does not exist."}
    if not directory.is_dir() or not (directory / ".git").exists():
        return {"ok": False, "message": "Selected workspace is not a Git repository."}
    git = shutil.which("git")
    if not git:
        return {"ok": False, "message": "Git is not installed or unavailable in PATH."}
    result = _start([git, "status", "--short", "--branch"], directory, 30)
    if not result.get("job_id"):
        return result
    return _wait_for_job(result["job_id"])


def open_visible_terminal(workspace, command):
    """Open a visible user terminal with a fixed approved command."""
    if command != "git status":
        return {"ok": False, "message": "Only the approved git status command is supported."}
    if not workspace:
        return {"ok": False, "message": "Provide the open workspace path."}
    try:
        directory = Path(workspace).expanduser().resolve(strict=True)
    except OSError:
        return {"ok": False, "message": "Workspace path does not exist."}
    if not directory.is_dir() or not (directory / ".git").exists():
        return {"ok": False, "message": "Selected workspace is not a Git repository."}
    if os.name == "nt":
        executable = shutil.which("wt.exe")
        if executable:
            argv = [executable, "-d", str(directory), "powershell.exe", "-NoExit",
                    "-Command", "git status"]
        else:
            executable = shutil.which("powershell.exe")
            if not executable:
                return {"ok": False, "message": "Windows Terminal and PowerShell are unavailable."}
            argv = [executable, "-NoExit", "-Command", "Set-Location -LiteralPath "
                    + "'" + str(directory).replace("'", "''") + "'; git status"]
        try:
            process = subprocess.Popen(argv, shell=False,
                                       creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except OSError as error:
            return {"ok": False, "message": f"Terminal could not open: {type(error).__name__}."}
        return {"ok": True, "pid": process.pid, "visible": True,
                "message": "A visible terminal opened with git status."}
    return {"ok": False, "message": "Visible terminal launch is supported on Windows only."}


def execute(name, arguments):
    arguments = arguments or {}
    if name == "terminal_status":
        return _snapshot(str(arguments.get("job_id", "")))
    if name == "terminal_cancel":
        job_id = str(arguments.get("job_id", ""))
        with _lock:
            job = _jobs.get(job_id)
            if not job:
                return {"ok": False, "message": "Unknown job ID."}
            process = job.get("process") if job["running"] else None
            if process:
                job["cancelled"] = True
        if process:
            _stop(process)
        return _snapshot(job_id)
    if name == "run_command":
        command = str(arguments.get("command", "")).strip()
        if not command:
            return {"ok": False, "message": "Command is required."}
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command] if os.name == "nt" else ["/bin/sh", "-c", command]
        return _start(argv, arguments.get("working_directory"), arguments.get("timeout_seconds", 60))
    if name == "install_software":
        package = str(arguments.get("package_id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", package):
            return {"ok": False, "message": "A valid exact package ID is required."}
        winget = shutil.which("winget") if os.name == "nt" else None
        if not winget:
            return {"ok": False, "message": "winget is unavailable on this computer."}
        installer_sha256 = _installer_hash(winget, package)
        return _start([winget, "install", "--id", package, "--exact", "--source", "winget",
                       "--accept-package-agreements",
                       "--accept-source-agreements", "--disable-interactivity"],
                      arguments.get("working_directory"), arguments.get("timeout_seconds", 600),
                      True, package, winget, installer_sha256=installer_sha256)
    return {"ok": False, "message": "Unknown terminal action."}


DECLARATIONS = [
    {"name": "run_command", "description": "Start a user-requested command. Poll terminal_status for stdout, stderr, exit code and success.", "parameters": {"type": "OBJECT", "properties": {"command": {"type": "STRING"}, "working_directory": {"type": "STRING"}, "timeout_seconds": {"type": "INTEGER"}}, "required": ["command"]}},
    {"name": "install_software", "description": "Install an exact Windows winget package. Poll terminal_status; report failures honestly.", "parameters": {"type": "OBJECT", "properties": {"package_id": {"type": "STRING"}, "working_directory": {"type": "STRING"}, "timeout_seconds": {"type": "INTEGER"}}, "required": ["package_id"]}},
    {"name": "terminal_status", "description": "Read terminal job result, output, timeout and administrator requirement.", "parameters": {"type": "OBJECT", "properties": {"job_id": {"type": "STRING"}}, "required": ["job_id"]}},
    {"name": "terminal_cancel", "description": "Cancel a running terminal or install job.", "parameters": {"type": "OBJECT", "properties": {"job_id": {"type": "STRING"}}, "required": ["job_id"]}},
]
