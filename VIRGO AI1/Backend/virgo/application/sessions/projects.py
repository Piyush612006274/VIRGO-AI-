"""Local projects that group existing Virgo conversations."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


class ProjectStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as database:
            database.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    instructions TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS project_sessions (
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL UNIQUE,
                    PRIMARY KEY (project_id, session_id)
                );
                """
            )

    @contextmanager
    def _connect(self):
        database = sqlite3.connect(self.database_path, timeout=10)
        try:
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                yield database
        finally:
            database.close()

    def create(self, name: str) -> str:
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("Project name must be 1 to 80 characters")
        project_id = uuid4().hex
        with self._connect() as database:
            database.execute(
                "INSERT INTO projects(project_id, name) VALUES (?, ?)",
                (project_id, name),
            )
        return project_id

    def list_projects(self) -> list[tuple[str, str, str]]:
        with self._connect() as database:
            return database.execute(
                "SELECT project_id, name, instructions FROM projects ORDER BY name COLLATE NOCASE"
            ).fetchall()

    def set_instructions(self, project_id: str, instructions: str) -> None:
        if len(instructions) > 4000:
            raise ValueError("Project instructions are too long")
        with self._connect() as database:
            cursor = database.execute(
                "UPDATE projects SET instructions=? WHERE project_id=?",
                (instructions.strip(), project_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Project was not found")

    def add_session(self, project_id: str, session_id: str) -> None:
        with self._connect() as database:
            database.execute(
                "INSERT INTO project_sessions(project_id, session_id) VALUES (?, ?) "
                "ON CONFLICT(session_id) DO UPDATE SET project_id=excluded.project_id",
                (project_id, session_id),
            )

    def remove_session(self, session_id: str) -> None:
        with self._connect() as database:
            database.execute(
                "DELETE FROM project_sessions WHERE session_id=?", (session_id,)
            )

    def context_for_session(self, session_id: str) -> tuple[str, str] | None:
        with self._connect() as database:
            row = database.execute(
                "SELECT projects.name, projects.instructions "
                "FROM projects JOIN project_sessions USING(project_id) "
                "WHERE project_sessions.session_id=?",
                (session_id,),
            ).fetchone()
        return None if row is None else (row[0], row[1])

    def sessions(self, project_id: str) -> list[str]:
        with self._connect() as database:
            return [
                row[0] for row in database.execute(
                    "SELECT session_id FROM project_sessions WHERE project_id=?",
                    (project_id,),
                )
            ]
