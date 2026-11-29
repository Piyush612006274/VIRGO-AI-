"""One explicitly requested, staged self-build with tested installation."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from virgo.capabilities.agents.coding import SENSITIVE_FILE_NAMES
from virgo.capabilities.creation import CreationGenerator
from virgo.contracts.models import CreationAction, CreationOperation, ToolRiskLevel


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _target(root: Path, relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or not relative or ".." in path.parts:
        raise ValueError("Choose one relative source file inside Virgo")
    if path.suffix.lower() != ".py" or path.name.lower() in SENSITIVE_FILE_NAMES:
        raise ValueError("Choose one Python source file")
    if path.parts[:2] not in (("Backend", "virgo"), ("Frontend", "apps")):
        raise ValueError("Choose a Virgo backend or desktop source file")
    candidate = root / path
    if candidate.is_symlink() or not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Target escapes the Virgo source directory")
    if not candidate.is_file() or candidate.stat().st_size > 80_000:
        raise ValueError("Choose one existing source file under 80 KB")
    return candidate


def read_capability_memory(root: Path, memory_path: Path) -> dict:
    """Keep the bounded source inventory aligned with the installed code."""
    previous = None
    if memory_path.exists():
        try:
            previous = json.loads(memory_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = None
    files = []
    for directory in (root / "Backend" / "virgo", root / "Frontend" / "apps"):
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            if len(files) >= 600 or path.stat().st_size > 80_000:
                continue
            source = path.read_bytes()
            try:
                tree = ast.parse(source, filename=str(path))
                description = (ast.get_docstring(tree) or "")[:180]
                names = [node.name for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))][:12]
            except (SyntaxError, UnicodeDecodeError):
                description, names = "", []
            files.append({"path": path.relative_to(root).as_posix(), "sha256": _hash(source),
                          "description": description, "symbols": names})
    memory = {"source_root": str(root.resolve()), "files": files}
    if previous == memory:
        return memory
    memory_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = memory_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(memory_path)
    return memory


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[\w]+", text.casefold()))


def diagnose_source(memory: dict, instruction: str) -> list[dict]:
    """Rank existing source files as reviewable leads, without claiming a root cause."""
    lowered = instruction.casefold()
    words = _terms(instruction) - {"virgo", "file", "code", "अपना", "अपने", "खुद"}
    hints = {
        "voice": {"voice", "audio", "speech", "mic", "microphone", "speaker", "सुन", "बोल", "आवाज", "आवाज़"},
        "browser": {"browser", "brave", "chrome", "edge", "tab", "website", "ब्राउज़र", "टैब"},
        "self_build": {"self", "build", "upgrade", "code", "source", "खुद", "कोड", "अपग्रेड"},
    }
    expanded = words.copy()
    for area, triggers in hints.items():
        if words & triggers or any(value in lowered for value in triggers if not value.isascii()):
            expanded.add(area)
    if words & {"interrupt", "interrupted", "silent", "silence", "stop", "stops"} or any(
        value in lowered for value in ("चुप", "कट", "रुक")
    ):
        expanded.update({"live", "voice", "audio"})
    if words & {"tab", "टैब", "click", "navigate", "navigation"}:
        expanded.add("interactive")
    ranked = []
    for item in memory.get("files", []):
        path = item["path"]
        if path.endswith("/__init__.py"):
            continue
        path_words = _terms(path.replace("/", " ").replace("_", " "))
        symbol_words = _terms(" ".join(item.get("symbols", [])))
        description_words = _terms(item.get("description", ""))
        matched_path = expanded & path_words
        matched_symbols = expanded & symbol_words
        matched_description = expanded & description_words
        score = 5 * len(matched_path) + 3 * len(matched_symbols) + len(matched_description)
        if score:
            ranked.append({"path": path, "score": score,
                           "evidence": sorted(matched_path | matched_symbols | matched_description)})
    return sorted(ranked, key=lambda item: (-item["score"], item["path"]))[:5]


@dataclass(frozen=True)
class Candidate:
    target: str
    original_sha256: str
    proposed_content: str
    provider: str
    checks: tuple[str, ...]
    status: str = "awaiting_user_verification"


def _validate_stage(root: Path, relative: str, content: str) -> tuple[str, ...]:
    """Compile the candidate and run the existing backend regression suite."""
    with tempfile.TemporaryDirectory(prefix="virgo-self-build-") as temporary:
        stage = Path(temporary)
        ignored = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".env", "*.pyc", "*.sqlite3", "*.log")
        for name in ("Backend", "Frontend"):
            shutil.copytree(root / name, stage / name, ignore=ignored)
        staged_target = stage / relative
        staged_target.write_text(content, encoding="utf-8")
        if staged_target.suffix == ".py":
            ast.parse(content, filename=relative)
        checks = ["source syntax: passed"]
        env = os.environ.copy()
        for key in tuple(env):
            if any(term in key.upper() for term in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")):
                env.pop(key, None)
        env["PYTHONPATH"] = os.pathsep.join(str(stage / name) for name in ("Backend", "Frontend"))
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["VIRGO_DATA_DIRECTORY"] = str(stage / "runtime-data")
        compiled = subprocess.run(
            [sys.executable, "-m", "compileall", "-q", str(stage / "Backend" / "virgo"),
             str(stage / "Frontend" / "apps")],
            cwd=stage, env=env, capture_output=True, text=True, timeout=60,
        )
        if compiled.returncode:
            raise RuntimeError("Python build failed: " + (compiled.stdout + compiled.stderr)[-3000:])
        checks.append("Python build: passed")
        tests = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(stage / "Backend" / "tests")],
            cwd=stage, env=env, capture_output=True, text=True, timeout=240,
        )
        if tests.returncode:
            raise RuntimeError("Backend tests failed: " + (tests.stdout + tests.stderr)[-3000:])
        checks.append("backend tests: passed")
        return tuple(checks)


class SelfBuildCycle:
    """Prepare in isolation and install only after the requested checks pass."""

    def __init__(self, root: Path, memory_path: Path, local,
                 validator: Callable[[Path, str, str], tuple[str, ...]] = _validate_stage):
        self.root = root.resolve(strict=True)
        self.memory_path = memory_path
        self.local = local
        self.validator = validator
        self.candidate: Candidate | None = None
        self.last_errors: tuple[str, ...] = ()

    def inspect(self) -> dict:
        return read_capability_memory(self.root, self.memory_path)

    def diagnose(self, instruction: str) -> list[dict]:
        if not instruction.strip():
            raise ValueError("Describe the problem to investigate")
        return diagnose_source(self.inspect(), instruction)

    def forget_memory(self, *, user_requested: bool) -> None:
        if not user_requested:
            raise PermissionError("Only an explicit user request may delete capability memory")
        self.memory_path.unlink(missing_ok=True)

    def prepare(self, instruction: str, relative: str, *, user_requested: bool) -> Candidate:
        if not user_requested or not instruction.strip():
            raise PermissionError("An explicit user task is required")
        self.candidate = None
        memory = self.inspect()
        target = _target(self.root, relative)
        original = target.read_bytes()
        text = original.decode("utf-8")
        operation = CreationOperation(
            action=CreationAction.UPDATE, target=relative,
            summary=instruction, risk_level=ToolRiskLevel.REVERSIBLE_WRITE,
            tool_name="edit_text_file", reversible=True, requires_permission=True,
        )
        context = next((item for item in memory["files"] if item["path"] == relative), None)
        prompt = f"{instruction}\nCapability memory: {json.dumps(context or {}, ensure_ascii=False)}"
        errors = []
        models = self.local.list_models()
        if not models:
            raise RuntimeError("Local SLM is unavailable; no source was changed")
        for attempt in range(3):
            model = models[attempt % len(models)]
            try:
                proposal = CreationGenerator(self.local).propose(
                    operation,
                    intent=prompt + ("\nFix the previous validation error: " + errors[-1][-1200:] if errors else ""),
                    model=model, existing_content=text,
                )
                if len(proposal.proposed_content.encode("utf-8")) > 80_000:
                    raise ValueError("Candidate exceeds the one-file review limit")
                if proposal.proposed_content == text:
                    raise ValueError("Candidate did not change the requested source file")
                checks = self.validator(self.root, relative, proposal.proposed_content)
                self.candidate = Candidate(relative, _hash(original), proposal.proposed_content,
                                           self.local.provider_name, checks)
                self.last_errors = tuple(errors)
                return self.candidate
            except Exception as error:
                errors.append(f"local attempt {attempt + 1}/{model}: {type(error).__name__}: {str(error)[:1200]}")
        self.last_errors = tuple(errors)
        raise RuntimeError("Local self-build attempts failed; original source is intact: " + " | ".join(errors))

    def accept(self, *, user_verified: bool = False, auto_install: bool = False) -> Path:
        if not (user_verified or auto_install) or self.candidate is None:
            raise PermissionError("A tested candidate and install authorization are required")
        candidate = self.candidate
        target = _target(self.root, candidate.target)
        if _hash(target.read_bytes()) != candidate.original_sha256:
            raise RuntimeError("Source changed after preview; prepare a new candidate")
        temporary = target.with_name(target.name + ".virgo-candidate")
        backup = target.with_name(target.name + ".virgo-backup")
        try:
            backup.write_bytes(target.read_bytes())
            temporary.write_bytes(candidate.proposed_content.encode("utf-8"))
            temporary.replace(target)
            if _hash(target.read_bytes()) != _hash(candidate.proposed_content.encode("utf-8")):
                raise RuntimeError("Installed source verification failed")
            ast.parse(target.read_text(encoding="utf-8"), filename=str(target))
        except Exception:
            if backup.exists():
                backup.replace(target)
            raise
        finally:
            temporary.unlink(missing_ok=True)
        self.candidate = None
        return target

    def reject(self) -> None:
        self.candidate = None
