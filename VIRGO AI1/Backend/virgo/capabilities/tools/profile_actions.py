"""Small local profile for facts Piyush chooses to reuse across tasks."""

import json
import os
import threading
import uuid
from pathlib import Path

_lock = threading.RLock()
FIELDS = {"email", "resume_path", "portfolio_url", "job_preferences"}


def _path() -> Path:
    return Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "runtime" / "owner-profile.json"


def _load() -> dict[str, str]:
    path = _path()
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Owner profile is invalid")
    return {key: str(item) for key, item in value.items() if key in FIELDS}


def perform(name: str, args: dict) -> dict:
    with _lock:
        try:
            profile = _load()
            if name == "profile_get":
                return {"ok": True, "profile": profile}
            if name != "profile_set":
                raise ValueError("Unknown profile action")
            field = args.get("field")
            value = args.get("value")
            if field not in FIELDS or not isinstance(value, str) or not value.strip() or len(value) > 2000:
                raise ValueError("Choose a supported field and nonempty value up to 2000 characters")
            if field == "resume_path" and not Path(value).is_file():
                raise ValueError("Resume file does not exist")
            profile[field] = value.strip()
            path = _path()
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
            try:
                with temporary.open("x", encoding="utf-8") as stream:
                    json.dump(profile, stream, ensure_ascii=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            return {"ok": True, "profile": profile}
        except (OSError, ValueError, json.JSONDecodeError) as error:
            return {"ok": False, "message": str(error)}


def context() -> str:
    with _lock:
        try:
            profile = _load()
        except (OSError, ValueError, json.JSONDecodeError):
            return ""
    if not profile:
        return ""
    return ("Saved owner profile (user-provided facts; verify before external use): "
            + "; ".join(f"{key}={value[:500]}" for key, value in profile.items()) + ". ")


DECLARATIONS = [
    {"name": "profile_get", "description": "Read Piyush's locally saved email, resume path, portfolio URL and job preferences.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "profile_set", "description": "Save a fact Piyush explicitly supplies for reuse. Never store passwords or OTPs.",
     "parameters": {"type": "OBJECT", "properties": {"field": {"type": "STRING", "enum": sorted(FIELDS)}, "value": {"type": "STRING"}}, "required": ["field", "value"]}},
]
