import sqlite3
from threading import Event, Thread

import pytest

from virgo.application.capability_registry import CapabilityRegistry, CapabilityState
from virgo.application.resources import ResourceManager
from virgo.contracts.errors import StorageError
from virgo.contracts.models import SessionMessage, SessionMessageRole
from virgo.infrastructure.config import load_settings
from virgo.infrastructure.storage import SQLiteSessionRepository
from virgo.providers.stt.faster_whisper_provider import (
    FasterWhisperBackend,
    FasterWhisperProviderConfiguration,
)


def test_persistence_restart_and_session_delete(tmp_path):
    db = tmp_path / "sessions.sqlite3"
    repo = SQLiteSessionRepository(db)
    repo.initialize()
    session = repo.create_session(title="Hindi conversation")
    message = SessionMessage.create(
        session_id=session.session_id, role=SessionMessageRole.USER, text="Namaste"
    )
    repo.append_message(message)
    repo.close()
    repo = SQLiteSessionRepository(db)
    repo.initialize()
    assert repo.get_session(session.session_id).title == "Hindi conversation"
    assert repo.load_history(session.session_id)[0].text == "Namaste"
    repo.delete_session(session.session_id)
    assert repo.load_history(session.session_id) == ()
    repo.close()


def test_migration_keeps_original_database(tmp_path):
    db = tmp_path / "sessions.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE sessions(session_id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT, title TEXT)"
        )
        conn.execute("PRAGMA user_version=1")
    repo = SQLiteSessionRepository(db)
    repo.initialize()
    repo.close()
    with sqlite3.connect(db.with_suffix(".pre-v2.sqlite3")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone()[0] == 1
        assert "archived_at" not in [
            row[1] for row in backup.execute("PRAGMA table_info(sessions)")
        ]
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2


def test_future_schema_is_preserved(tmp_path):
    db = tmp_path / "sessions.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(StorageError):
        SQLiteSessionRepository(db).initialize()
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 999


def test_queue_cancellation_does_not_release_active_task():
    manager = ResourceManager()
    cancel = Event()
    result = []

    def queued():
        try:
            with manager.acquire("image", cancel):
                result.append("incorrectly ran")
        except InterruptedError:
            result.append("cancelled")

    with manager.acquire("chat"):
        thread = Thread(target=queued)
        thread.start()
        cancel.set()
        thread.join(2)
        assert result == ["cancelled"]
        assert manager.active == "chat"
    with manager.acquire("image"):
        assert manager.active == "image"


def test_unload_failure_releases_lane():
    manager = ResourceManager()

    def fail():
        raise RuntimeError("unload failed")

    manager.register("chat", fail)
    with pytest.raises(RuntimeError), manager.acquire("image"):
        pass
    assert manager.active is None


def test_registry_snapshots_are_immutable():
    registry = CapabilityRegistry()
    registry.record("chat", CapabilityState.MISSING_MODEL, "No model")
    before = registry.snapshot()
    registry.record("chat", CapabilityState.READY, "Installed model")
    assert before[0].state == CapabilityState.MISSING_MODEL
    assert registry.snapshot()[0].state == CapabilityState.READY


def test_configuration_uses_per_user_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    settings = load_settings(environment={})
    assert settings.data_directory == tmp_path / "VIRGO"
    assert settings.logging_directory.is_relative_to(settings.data_directory)
    custom = load_settings(
        environment={"VIRGO_DATA_DIRECTORY": str(tmp_path / "custom")}
    )
    assert custom.data_directory == tmp_path / "custom"


def test_stt_model_loader_forbids_implicit_download(monkeypatch):
    observed = {}

    class Module:
        def WhisperModel(self, name, **kwargs):
            observed.update(kwargs)
            return object()

    monkeypatch.setattr(
        "virgo.providers.stt.faster_whisper_provider.import_module",
        lambda name: Module(),
    )
    FasterWhisperBackend().load_model(
        FasterWhisperProviderConfiguration(model_name="base")
    )
    assert observed["local_files_only"] is True

