"""Rust-backed allowlisted validation process execution."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from importlib import import_module
from pathlib import Path
from threading import Event
from typing import Protocol, cast

from virgo.contracts.errors import (
    OperationTimeoutError,
    SecurityViolationError,
    ToolExecutionError,
)
from virgo.contracts.models import ProcessRequest, ProcessResult, ValidationStatus

_NODE = shutil.which("node") or ""
_NPM_CLI = (Path(_NODE).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
            if _NODE else Path("__unavailable_npm_cli__"))
_NPM = _NODE if _NPM_CLI.is_file() else ""

TOOL_COMMANDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "python_compile": (sys.executable, ("-m", "compileall", "-q")),
    "pytest": (sys.executable, ("-m", "pytest")),
    "ruff": (sys.executable, ("-m", "ruff", "check")),
    "mypy": (sys.executable, ("-m", "mypy")),
    "black_check": (sys.executable, ("-m", "black", "--check")),
    "npm_test": (_NPM, (str(_NPM_CLI), "test")),
    "npm_build": (_NPM, (str(_NPM_CLI), "run", "build")),
    "tsc_no_emit": (_NPM, (str(_NPM_CLI), "exec", "--no", "--", "tsc", "--noEmit")),
    "cargo_test": (shutil.which("cargo") or "", ("test",)),
    "cargo_check": (shutil.which("cargo") or "", ("check",)),
    "git_head": (shutil.which("git") or "", ("rev-parse", "HEAD")),
    "git_status": (shutil.which("git") or "", ("status", "--porcelain")),
    "git_branch": (shutil.which("git") or "", ("switch", "-c")),
    "git_add": (shutil.which("git") or "", ("add", "--")),
    "git_commit": (shutil.which("git") or "", ("commit", "-m")),
}
_EXTERNAL_VALIDATORS = {"npm_test", "npm_build", "tsc_no_emit", "cargo_test", "cargo_check"}


def _bounded_output(handle):
    handle.seek(0, 2)
    handle.seek(max(0, handle.tell() - 20_000))
    return handle.read().decode("utf-8", errors="replace")


def _stop_tree(process):
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if process.poll() is None:
        process.kill()


def _run_external_validator(executable, args, cwd, timeout, cancellation, request_id):
    """Run only fixed Node/Cargo validators; never pass a shell command string."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            [executable, *args], cwd=cwd, stdout=out, stderr=err,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                if cancellation.cancelled:
                    _stop_tree(process)
                    break
                if time.monotonic() >= deadline:
                    _stop_tree(process)
                    raise OperationTimeoutError(
                        "Validation process exceeded its timeout", source_module=__name__
                    )
                time.sleep(0.05)
        finally:
            if process.poll() is None:
                _stop_tree(process)
            process.wait(timeout=5)
        stdout, stderr = _bounded_output(out), _bounded_output(err)
    return ProcessResult(
        request_id=request_id, exit_code=process.returncode or 0,
        stdout=stdout, stderr=stderr,
        status=(ValidationStatus.CANCELLED if cancellation.cancelled else
                ValidationStatus.PASSED if process.returncode == 0 else ValidationStatus.FAILED),
    )


class _RustProcessProtocol(Protocol):
    def run_validation_process(
        self,
        executable: str,
        arguments: list[str],
        working_directory: str,
        timeout_ms: int,
        cancellation_marker: str,
    ) -> tuple[int, str, str, bool, bool]: ...


class CancellationToken:
    def __init__(self) -> None:
        self._event = Event()
        self._marker = Path(tempfile.gettempdir()) / f"virgo-cancel-{id(self)}"
        self._marker.unlink(missing_ok=True)

    @property
    def marker(self) -> Path:
        return self._marker

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        self._marker.touch(exist_ok=True)

    def close(self) -> None:
        self._marker.unlink(missing_ok=True)


class ValidationProcessTool:
    """Expose fixed validation commands, never raw shell strings."""

    def __init__(self, approved_workspace: Path) -> None:
        if not approved_workspace.is_absolute() or not approved_workspace.is_dir():
            raise SecurityViolationError(
                "Approved validation workspace is invalid", source_module=__name__
            )
        self._workspace = approved_workspace.resolve(strict=True)

    def run(
        self, request: ProcessRequest, cancellation: CancellationToken
    ) -> ProcessResult:
        if request.tool_name not in TOOL_COMMANDS:
            raise SecurityViolationError(
                "Validation command is not allowlisted", source_module=__name__
            )
        executable, prefix = TOOL_COMMANDS[request.tool_name]
        if not executable or not Path(executable).is_file():
            raise ToolExecutionError(
                "Allowlisted validation tool is unavailable", source_module=__name__
            )
        workspace = Path(request.working_directory)
        if not workspace.is_absolute() or not workspace.is_dir():
            raise SecurityViolationError(
                "Validation working directory is invalid", source_module=__name__
            )
        resolved_workspace = workspace.resolve(strict=True)
        if (
            resolved_workspace != self._workspace
            and self._workspace not in resolved_workspace.parents
        ):
            raise SecurityViolationError(
                "Validation working directory is outside the approved workspace",
                source_module=__name__,
            )
        if any(
            argument in {"|", ";", "&&", "||", ">", "<"}
            for argument in request.arguments
        ):
            raise SecurityViolationError(
                "Shell syntax is not accepted as a process argument",
                source_module=__name__,
            )
        if any(
            Path(argument).is_absolute() or ".." in Path(argument).parts
            for argument in request.arguments
        ):
            raise SecurityViolationError(
                "Validation arguments escape the approved workspace",
                source_module=__name__,
            )
        if cancellation.cancelled:
            return ProcessResult(
                request_id=request.request_id,
                exit_code=-1,
                stdout="",
                stderr="",
                status=ValidationStatus.CANCELLED,
            )
        if request.tool_name in _EXTERNAL_VALIDATORS:
            try:
                return _run_external_validator(
                    executable, [*prefix, *request.arguments], str(resolved_workspace),
                    request.timeout_seconds, cancellation, request.request_id,
                )
            except OSError as error:
                raise ToolExecutionError(
                    "Validation process could not run", technical_detail=str(error),
                    source_module=__name__, cause=error,
                ) from error
        try:
            core = cast(_RustProcessProtocol, import_module("virgo._rust_core"))
            code, stdout, stderr, timed_out, cancelled = core.run_validation_process(
                executable,
                [*prefix, *request.arguments],
                str(resolved_workspace),
                int(request.timeout_seconds * 1000),
                str(cancellation.marker),
            )
        except (ValueError, PermissionError, OSError) as error:
            raise ToolExecutionError(
                "Validation process could not run",
                technical_detail=str(error),
                source_module=__name__,
                cause=error,
            ) from error
        if timed_out:
            raise OperationTimeoutError(
                "Validation process exceeded its timeout", source_module=__name__
            )
        status = (
            ValidationStatus.CANCELLED
            if cancelled
            else ValidationStatus.PASSED if code == 0 else ValidationStatus.FAILED
        )
        return ProcessResult(
            request_id=request.request_id,
            exit_code=code,
            stdout=stdout,
            stderr=stderr,
            status=status,
        )
