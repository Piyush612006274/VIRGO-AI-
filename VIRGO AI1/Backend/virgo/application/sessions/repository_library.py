"""Save user-requested public GitHub repositories for chat context."""
import os
from contextlib import closing
import re
import sqlite3
import subprocess
from pathlib import Path
from uuid import uuid4
from virgo.application.sessions.repository_analyzer import RepositoryAnalyzer

_URL = re.compile(r'^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$', re.I)


class RepositoryLibrary:
    def __init__(self, root):
        self.root = Path(root) / 'repositories'
        self.db = Path(root) / 'projects' / 'repositories.sqlite3'
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS repos (id TEXT PRIMARY KEY, url TEXT NOT NULL, path TEXT NOT NULL, scope TEXT NOT NULL, session_id TEXT)')
        self.analyzer = RepositoryAnalyzer(self.db)

    def save(self, url, scope, session_id=None):
        match = _URL.fullmatch(url.strip())
        if not match or any(part in {'.', '..'} for part in match.groups()):
            raise ValueError('Use a GitHub HTTPS repository URL.')
        if scope not in {'all', 'session'} or (scope == 'session' and not session_id):
            raise ValueError('Select all chats or an active conversation.')
        canonical = f'https://github.com/{match.group(1)}/{match.group(2)}.git'
        rid = uuid4().hex
        target = self.root / rid
        self.root.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        result = subprocess.run(['git', 'clone', '--depth', '1', '--', canonical, str(target)],
                                capture_output=True, text=True, timeout=120, env=env,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise ValueError('GitHub clone failed. Check the public repository URL, Git and your internet connection.')
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('INSERT INTO repos VALUES (?, ?, ?, ?, ?)', (rid, canonical, str(target), scope, session_id if scope == 'session' else None))
        self.analyzer.index(rid, target)
        return canonical

    def context(self, session_id, query=""):
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute("SELECT id,url,path,scope FROM repos WHERE scope='all' OR (scope='session' AND session_id=?) ORDER BY rowid DESC LIMIT 4", (session_id,)).fetchall()
        items = []
        for rid, url, path, scope in rows:
            folder = Path(path)
            if not folder.is_dir():
                continue
            description = self.analyzer.source_summary(rid, folder, query)[:8000]
            items.append((url, scope, str(folder), description))
        return items

    def index_status(self, url):
        canonical = url.rstrip("/")
        if not canonical.endswith(".git"):
            canonical += ".git"
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT id FROM repos WHERE url=? ORDER BY rowid DESC LIMIT 1", (canonical,)).fetchone()
        return None if row is None else self.analyzer.status(row[0])
