"""Persistent task progress for Virgo's multi-step work."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

_lock = threading.RLock()
_STATUSES = {"active", "waiting", "complete", "stopped"}


def _store_path() -> Path:
    return Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "runtime" / "tasks.json"


def _load() -> list[dict]:
    path = _store_path()
    if not path.exists():
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError("Task store is invalid")
    return value


def _save(tasks: list[dict]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(tasks, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _text(value: object, field: str, limit: int = 1000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must contain 1 to {limit} characters")
    return value.strip()


def perform(name: str, args: dict) -> dict:
    """Create, update, inspect and finish tasks without losing prior history."""
    with _lock:
        try:
            tasks = _load()
            if name == "task_list":
                return {"ok": True, "tasks": tasks[-50:]}
            if name == "task_start":
                title = _text(args.get("title"), "title", 200)
                objective = _text(args.get("objective"), "objective")
                now = datetime.now(UTC).isoformat()
                for task in tasks:
                    if task["status"] == "active":
                        task["status"] = "waiting"
                        task["updated_at"] = now
                task = {"task_id": uuid.uuid4().hex, "title": title,
                        "objective": objective, "status": "active", "step": "",
                        "blocker": "", "evidence": "", "verification": None, "created_at": now,
                        "updated_at": now}
                tasks.append(task)
                _save(tasks)
                return {"ok": True, "task": task}
            task_id = _text(args.get("task_id"), "task_id", 64)
            task = next((item for item in tasks if item["task_id"] == task_id), None)
            if task is None:
                raise ValueError("Task not found")
            if name == "task_update":
                status = args.get("status", "active")
                if status not in {"active", "waiting"}:
                    raise ValueError("Status must be active or waiting")
                task["status"] = status
                task["step"] = _text(args.get("step"), "step")
                task["blocker"] = str(args.get("blocker") or "")[:1000]
                task["verification"] = None
            elif name == "task_verify":
                source = args.get("source")
                target = _text(args.get("target"), "target")
                if source == "file_exists":
                    observed = Path(target).is_file()
                    description = "File exists" if observed else "File missing"
                elif source == "browser_text":
                    from virgo.capabilities.browser.interactive import perform as browser
                    page = browser("browser_read", {})
                    observed = bool(page.get("ok") and target.casefold() in (
                        str(page.get("page_text_untrusted", "")) + " " + str(page.get("title", ""))
                    ).casefold())
                    description = str(page.get("url") or page.get("title") or page.get("message") or "Browser page")[:300]
                elif source == "command_success":
                    from virgo.capabilities.tools.terminal import execute
                    job = execute("terminal_status", {"job_id": target})
                    observed = bool(job.get("ok") and not job.get("running"))
                    description = f"Command exit code {job.get('exit_code', 'unknown')}"
                else:
                    raise ValueError("Choose file_exists, browser_text or command_success")
                task["verification"] = {"source": source, "target": target[:300],
                                        "observed": observed, "description": description,
                                        "checked_at": datetime.now(UTC).isoformat()}
                task["updated_at"] = datetime.now(UTC).isoformat()
                _save(tasks)
                return {"ok": observed, "verification": task["verification"]}
            elif name == "task_complete":
                if not (task.get("verification") or {}).get("observed"):
                    raise ValueError("Verify the result with task_verify before completing")
                task["status"] = "complete"
                task["evidence"] = _text(args.get("evidence"), "evidence")
                task["blocker"] = ""
            elif name == "task_stop":
                task["status"] = "stopped"
            else:
                raise ValueError("Unknown task action")
            task["updated_at"] = datetime.now(UTC).isoformat()
            _save(tasks)
            return {"ok": True, "task": task}
        except (OSError, ValueError, json.JSONDecodeError) as error:
            return {"ok": False, "message": str(error)}


def resume_context() -> str:
    """A bounded reminder for a new Gemini Live connection."""
    with _lock:
        try:
            tasks = _load()
        except (OSError, ValueError, json.JSONDecodeError):
            return ""
        pending = [task for task in tasks if task.get("status") in {"active", "waiting"}]
        if not pending:
            return ""
        task = pending[-1]
        return ("Saved unfinished task: " + task.get("title", "")[:200]
                + ". Objective: " + task.get("objective", "")[:1000]
                + ". Last step: " + task.get("step", "")[:500]
                + ". Blocker: " + task.get("blocker", "")[:500]
                + ". Use task_list to inspect before continuing; a new user request takes priority. ")


DECLARATIONS = [
    {"name": "task_start", "description": "Persist a new multi-step user task so it survives Virgo restarts.",
     "parameters": {"type": "OBJECT", "properties": {"title": {"type": "STRING"}, "objective": {"type": "STRING"}}, "required": ["title", "objective"]}},
    {"name": "task_list", "description": "List saved tasks and their progress, including unfinished tasks after restart.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "task_update", "description": "Save the current step and exact blocker or mark a task waiting for user input.",
     "parameters": {"type": "OBJECT", "properties": {"task_id": {"type": "STRING"}, "step": {"type": "STRING"}, "status": {"type": "STRING", "enum": ["active", "waiting"]}, "blocker": {"type": "STRING"}}, "required": ["task_id", "step"]}},
    {"name": "task_complete", "description": "Mark a task complete only with observed completion evidence.",
     "parameters": {"type": "OBJECT", "properties": {"task_id": {"type": "STRING"}, "evidence": {"type": "STRING"}}, "required": ["task_id", "evidence"]}},
    {"name": "task_verify", "description": "Check a real completion signal from a file, current browser page or finished command before marking a task complete.",
     "parameters": {"type": "OBJECT", "properties": {"task_id": {"type": "STRING"}, "source": {"type": "STRING", "enum": ["file_exists", "browser_text", "command_success"]}, "target": {"type": "STRING"}}, "required": ["task_id", "source", "target"]}},
    {"name": "task_stop", "description": "Stop a saved task when Piyush asks to stop it.",
     "parameters": {"type": "OBJECT", "properties": {"task_id": {"type": "STRING"}}, "required": ["task_id"]}},
]
