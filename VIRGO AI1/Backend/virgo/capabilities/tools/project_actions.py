"""Prepare and package local coding projects for Virgo's build workflow."""

from __future__ import annotations

import os
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 256_000_000
MAX_FILES = 5000
EXCLUDE = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}


def _directory(name: str) -> Path:
    root = Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / name
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_member(name: str) -> PurePosixPath:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts) or ":" in path.parts[0]:
        raise ValueError("ZIP contains an unsafe path")
    return path


def extract(path: str) -> dict:
    source = Path(path).expanduser()
    if not source.is_absolute() or not source.is_file() or source.suffix.casefold() != ".zip":
        return {"ok": False, "message": "Provide an existing absolute ZIP file path."}
    target = _directory("projects") / (source.stem[:48] + "-" + uuid.uuid4().hex[:8])
    try:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES or sum(item.file_size for item in entries) > MAX_ARCHIVE_BYTES:
                raise ValueError("ZIP exceeds project extraction limits")
            for item in entries:
                relative = _safe_member(item.filename)
                if stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError("ZIP contains a symbolic link")
                destination = target.joinpath(*relative.parts)
                if item.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as incoming, destination.open("xb") as outgoing:
                        while chunk := incoming.read(1024 * 1024):
                            outgoing.write(chunk)
        return {"ok": True, "project_root": str(target.resolve()), "files": len(entries),
                "message": "Project extracted. Inspect files, run its build/tests, and fix failures before packaging."}
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        return {"ok": False, "message": str(error)}


def package(path: str) -> dict:
    source = Path(path).expanduser()
    if not source.is_absolute() or not source.is_dir():
        return {"ok": False, "message": "Provide an existing absolute project directory."}
    output = _directory("exports") / (source.name + "-" + uuid.uuid4().hex[:8] + ".zip")
    try:
        files = [item for item in source.rglob("*") if item.is_file()
                 and not any(part in EXCLUDE for part in item.relative_to(source).parts)
                 and item.name not in {".env", ".env.local"}]
        if len(files) > MAX_FILES or sum(item.stat().st_size for item in files) > MAX_ARCHIVE_BYTES:
            raise ValueError("Project exceeds packaging limits")
        if any(item.is_symlink() for item in files):
            raise ValueError("Project contains a symbolic link")
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in files:
                archive.write(item, item.relative_to(source).as_posix())
        return {"ok": True, "zip_path": str(output.resolve()), "files": len(files),
                "message": "Project packaged; this does not by itself verify the build or UI."}
    except (OSError, ValueError) as error:
        output.unlink(missing_ok=True)
        return {"ok": False, "message": str(error)}


def perform(name: str, args: dict) -> dict:
    if name == "project_extract":
        return extract(str(args.get("path", "")))
    if name == "project_package":
        return package(str(args.get("path", "")))
    return {"ok": False, "message": "Unknown project action"}


DECLARATIONS = [
    {"name": "project_extract", "description": "Safely extract a user-provided ZIP into Virgo's local project workspace and return its absolute path.",
     "parameters": {"type": "OBJECT", "properties": {"path": {"type": "STRING"}}, "required": ["path"]}},
    {"name": "project_package", "description": "Package a local project directory as ZIP after building and testing it; excludes common caches and .env files.",
     "parameters": {"type": "OBJECT", "properties": {"path": {"type": "STRING"}}, "required": ["path"]}},
]
