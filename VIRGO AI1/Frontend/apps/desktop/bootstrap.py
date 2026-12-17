"""Explicit, side-effect-free desktop application bootstrap."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.contracts.errors import UnknownInternalError, VirgoError
from virgo.infrastructure.config import load_settings
from virgo.infrastructure.logging import LoggingRuntime, configure_logging


def run(
    arguments: Sequence[str] | None = None,
    *,
    config_file: Path | None = None,
    reload_roots: tuple[Path, ...] = (),
) -> int:
    """Start the minimal desktop shell and return its controlled exit code."""
    logging_runtime: LoggingRuntime | None = None
    window: VirgoMainWindow | None = None
    instance_lock = None
    try:
        settings = load_settings(config_file)
        settings.data_directory.mkdir(parents=True, exist_ok=True)
        instance_lock = QLockFile(str(settings.data_directory / "desktop.lock"))
        if not instance_lock.tryLock(0):
            print("VIRGO is already running for this data directory.")
            return 2
        logging_runtime = configure_logging(settings)
        application = _get_or_create_application(arguments)
        if getattr(sys, "frozen", False):
            from virgo.capabilities.user_activity import SupabaseActivityClient

            activity_client = SupabaseActivityClient.from_environment(settings.data_directory)
            if activity_client is not None:
                from apps.desktop.remote_login import RemoteLoginDialog

                login_dialog = RemoteLoginDialog(activity_client)
            else:
                QMessageBox.critical(
                    None,
                    "Virgo sign-in is not configured",
                    "This tester build needs the public Supabase project URL and anon key in "
                    "%LOCALAPPDATA%\\VirgoAI\\config.env. Ask the workspace owner to "
                    "configure the service before signing in.",
                )
                return 1
            if login_dialog.exec() != login_dialog.DialogCode.Accepted:
                return 0
        window = VirgoMainWindow(settings)
        resume_file = settings.data_directory / "reload-session"
        resume_session = None
        if reload_roots and resume_file.is_file():
            resume_session = resume_file.read_text(encoding="utf-8").strip()
            resume_file.unlink()
        window.show()
        if window.controller is not None:
            QTimer.singleShot(0, lambda: window.controller.start(resume_session=resume_session))
        if reload_roots:
            _watch_sources(application, window, reload_roots, resume_file)
        return application.exec()
    except VirgoError:
        _log_startup_failure(logging_runtime)
        raise
    except Exception as error:
        _log_startup_failure(logging_runtime)
        raise UnknownInternalError(
            "Desktop application startup failed",
            technical_detail=str(error),
            user_safe_explanation="Virgo AI could not start safely.",
            source_module=__name__,
            cause=error,
        ) from error
    finally:
        if window is not None and window.controller is not None:
            window.controller.close()
        if logging_runtime is not None:
            logging_runtime.shutdown()
        if instance_lock is not None:
            instance_lock.unlock()


def _source_snapshot(roots: tuple[Path, ...]) -> dict[Path, tuple[int, int]]:
    snapshot = {}
    for root in roots:
        for path in root.rglob("*.py"):
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            snapshot[path] = (stat.st_mtime_ns, stat.st_size)
    return snapshot


def _watch_sources(application, window, roots, resume_file):
    original = previous = _source_snapshot(roots)
    timer = QTimer(window)
    timer.setInterval(1250)

    def check():
        nonlocal previous
        try:
            current = _source_snapshot(roots)
        except OSError:
            return
        stable = current == previous
        previous = current
        if not stable or current == original:
            return
        controller = window.controller
        if controller is not None and controller.reload_busy:
            return
        try:
            resume_file.write_text(
                controller.session_lifecycle.active_session_id or "" if controller else "",
                encoding="utf-8",
            )
        except OSError:
            return
        timer.stop()
        application.exit(75)

    timer.timeout.connect(check)
    timer.start()


def _get_or_create_application(arguments: Sequence[str] | None) -> QApplication:
    existing_application = QApplication.instance()
    if isinstance(existing_application, QApplication):
        return existing_application
    if existing_application is not None:
        raise RuntimeError("A non-GUI Qt application already exists")
    application_arguments = list(sys.argv if arguments is None else arguments)
    return QApplication(application_arguments)


def _log_startup_failure(logging_runtime: LoggingRuntime | None) -> None:
    if logging_runtime is not None:
        logging_runtime.logger.exception("Desktop application startup failed")
