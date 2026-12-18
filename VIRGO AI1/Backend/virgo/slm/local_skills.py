"""Teach the local assistant named app routines without running generated code.

Only a direct user turn can propose a routine. The next turn must explicitly
approve learning. Learning checks app availability, it does not launch anything.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from virgo.capabilities.tools.installed_apps import resolve_app
from virgo.capabilities.tools.local_voice_commands import APP_ALIASES
from virgo.slm.local_actions import requested_app


_YES = {
    "haan", "haa", "han", "ha", "ji haan", "haan seekho", "haan sikho",
    "yes", "yes please", "yes learn it", "हाँ", "हां", "हाँ सीखो", "जी हाँ", "जी हां",
    "ji ha", "ji haa", "ji han", "haan ji", "haan ji seekho", "haa sikho", "haa seekho",
}
_NO = {"no", "no thanks", "cancel", "stop", "nahi", "nahin", "mat seekho", "नहीं"}
_OPEN = re.compile(r"^(?:open|launch|start) | (?:kholo|khol do|open karo|खोलो|खोल दो|ओपन करो)$")
_SPLIT = re.compile(r"\s+(?:and then|and|aur|then|phir|fir|और|फिर)\s+|,\s*")
_NAME = r"[a-z\u0900-\u0963][a-z0-9\u0900-\u0963]*(?: [a-z0-9\u0900-\u0963]+){0,4}"
_NAMED = re.compile(
    rf"(?:run|start) ({_NAME})|({_NAME}) (?:chalao|start karo|shuru karo|on karo|चलाओ|चालू करो)"
)
_VERB = r"(install|uninstall|delete|download|upload|schedule|automate)"
_UNKNOWN = re.compile(
    rf"{_VERB} .+|.+ {_VERB} (?:karo|kar do)"
    r"|(edit) (?:.* )?(?:video|photo|image|audio)(?: .+)?"
    r"|(?:.* )?(?:video|photo|image|audio) (edit) (?:karo|kar do)"
)


def _apps(text: str) -> tuple[str, ...]:
    """Compile only complete, allowlisted app instructions, never arbitrary paths."""
    parts = _SPLIT.split(text)
    if not 1 <= len(parts) <= 4 or not _OPEN.search(text):
        return ()
    steps = tuple(APP_ALIASES.get(_OPEN.sub("", part), "") for part in parts)
    return steps if all(steps) and len(set(steps)) == len(steps) else ()


@dataclass(frozen=True)
class _Proposal:
    session_id: str | None
    name: str
    steps: tuple[str, ...]
    expires: float
    awaiting_steps: bool = False


class LocalSkills:
    """Pending consent is transient. Only validated, approved routines persist."""

    def __init__(self, directory: Path | None):
        self._database = directory / "app_routines.sqlite3" if directory else None
        self._temporary: dict[str, tuple[str, ...]] = {}
        self._pending: _Proposal | None = None

    def cancel(self) -> None:
        self._pending = None

    def _routine(self, name: str, save: tuple[str, ...] = ()) -> tuple[str, ...]:
        if self._database is None:
            if save:
                self._temporary.setdefault(name, save)
            return self._temporary.get(name, ())
        if not save and not self._database.exists():
            return ()
        self._database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._database, timeout=2)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS routines (name TEXT PRIMARY KEY, apps TEXT NOT NULL)")
            if save:
                db.execute("INSERT OR IGNORE INTO routines VALUES (?, ?)", (name, json.dumps(save)))
            row = db.execute("SELECT apps FROM routines WHERE name = ?", (name,)).fetchone()
            if row is None:
                return ()
            apps = json.loads(row[0])
            if (
                not isinstance(apps, list)
                or not 1 <= len(apps) <= 4
                or any(app not in APP_ALIASES.values() for app in apps)
                or len(set(apps)) != len(apps)
            ):
                raise ValueError("Invalid routine")
            return tuple(apps)

    def _learn(self, name: str, steps: tuple[str, ...]) -> str:
        # Resolve every target using the same installed-app lookup as open_app.
        # No side effects during a dry run, even if the last step fails.
        for app in steps:
            match, error = resolve_app(app)
            if error or not match:
                return f"{app} ka installed match verify nahi hua. Maine routine save nahi kiya."
        if self._routine(name, save=steps) != steps:
            return "Is naam ka doosra routine pehle se hai. Maine use badla nahi."
        command = f"run {name}" if _NAMED.fullmatch(f"run {name}") else f"{name} kholo"
        return (
            "Maine apps verify kar liye aur routine seekh liya hai. "
            f"Abhi koi app nahi khola. '{command}' bolenge toh main launch request bhej dungi."
        )

    def respond(self, text: str, session_id: str | None, execute) -> str | None:
        pending, self._pending = self._pending, None
        value = " ".join(text.casefold().strip().rstrip(".!।").split())
        if len(value) > 180 or "?" in value:
            return None
        try:
            if pending and pending.session_id == session_id and monotonic() < pending.expires:
                if value in _NO:
                    return "Theek hai, maine koi routine save nahi kiya."
                if pending.awaiting_steps:
                    steps = _apps(value)
                    if not steps:
                        return "Mujhe sirf supported apps kholne ke steps chahiye. Kuch save ya run nahi hua."
                    return self._learn(pending.name, steps)
                if value in _YES:
                    if pending.steps:
                        return self._learn(pending.name, pending.steps)
                    self._pending = _Proposal(session_id, pending.name, (), monotonic() + 180, True)
                    return "Kaun se apps kholun? Jaise 'Brave aur Calculator kholo'. Main pehle apps verify karungi."
            return self._request(value, session_id, execute)
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return "Main routine verify nahi kar paayi. Iska result confirm nahi hua."

    def _request(self, value: str, session_id: str | None, execute) -> str | None:
        steps = _apps(value)
        named = _NAMED.fullmatch(value)
        if len(steps) >= 2:
            name = " aur ".join(steps)
        elif named:
            if requested_app(value):
                return None  # Existing single-app commands need no teaching.
            name = named[1] or named[2]
        elif unknown := _UNKNOWN.fullmatch(value):
            # Offer only the part we can actually teach. Do not retain the task,
            # a message recipient or file names, or bind the original verb to a launch.
            verb = next(group for group in unknown.groups() if group)
            name = f"{verb} mode"
            if self._routine(name):
                return (
                    f"Ye kaam local mode mein nahi kar sakti. 'run {name}' se "
                    "sirf aapke chune hue apps khol sakti hoon."
                )
            self._pending = _Proposal(session_id, name, (), monotonic() + 180)
            return (
                "Mujhe ye kaam local mode mein abhi nahi aata. "
                f"Kya main '{name}' ke liye sirf apps kholne ka routine seekh kar "
                "is device par save karun?"
            )
        else:
            return None
        learned = self._routine(name)
        if not learned:
            self._pending = _Proposal(session_id, name, steps, monotonic() + 180)
            return (
                f"Mujhe '{name}' ka routine abhi nahi aata. Kya aap chahte hain ki main "
                "iske liye apps kholne ke steps seekhun aur is device par save karun?"
            )
        if steps and steps != learned:
            return "Saved routine aur aapke steps match nahi karte. Maine koi app nahi khola."
        sent = []
        for app in learned:
            result = execute("open_app", {"app": app}, instruction=value)
            if not result.get("ok"):
                return f"{app} ki launch request fail hui. Isse pehle {len(sent)} request bheji gayi."
            sent.append(app)
        return f"Maine {', '.join(sent)} ke liye launch request bhej di hai."
