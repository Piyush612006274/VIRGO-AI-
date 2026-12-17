"""Propose a bounded Jump to latest repair without model inference."""

import re
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path
from tempfile import NamedTemporaryFile

from .self_build_cycle import _target, _validate_staged_changes


@dataclass(frozen=True)
class UIRepairCandidate:
    root: Path
    changes: tuple[tuple[str, bytes, bytes], ...]
    report: str

    def install(self) -> None:
        targets = [
            (_target(self.root, relative, max_bytes=256_000), before, after)
            for relative, before, after in self.changes
        ]
        if any(path.read_bytes() != before for path, before, _ in targets):
            raise ValueError("Source changed after validation. Prepare the repair again.")
        replaced = []
        try:
            for path, before, after in targets:
                if path.read_bytes() != before:
                    raise ValueError("Source changed during installation.")
                _replace_bytes(path, after)
                replaced.append((path, before))
        except Exception:
            for path, before in reversed(replaced):
                _replace_bytes(path, before)
            raise


def _replace_bytes(path: Path, content: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_jump_to_latest_repair(root: Path) -> UIRepairCandidate:
    paths = (
        "Frontend/apps/desktop/views/stage_one.py",
        "Frontend/apps/desktop/views/shell_view.py",
    )
    max_bytes = 256_000
    raw = [_target(root, path, max_bytes=max_bytes).read_bytes() for path in paths]
    original = [content.decode("utf-8").replace("\r\n", "\n") for content in raw]
    patched = propose_jump_to_latest_repair(*original)
    changes = {path: after for path, before, after in zip(paths, original, patched)
               if before != after}
    if not changes:
        return UIRepairCandidate(root, (), "The checked button width and chat background are already correct.")
    checks = _validate_staged_changes(root, changes, max_bytes=max_bytes)
    diffs = [
        "".join(unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                             fromfile=path, tofile=path))
        for path, before, after in zip(paths, original, patched) if path in changes
    ]
    entries = tuple(
        (path, before, (changes[path].replace("\n", "\r\n") if b"\r\n" in before else changes[path]).encode("utf-8"))
        for path, before in zip(paths, raw) if path in changes
    )
    return UIRepairCandidate(root, entries, "\n".join((*checks, "", *diffs)))


def propose_jump_to_latest_repair(view: str, theme: str) -> tuple[str, str]:
    """Preserve selectors and unrelated code while restoring chat styling."""
    width = re.compile(r"(self\.jump_to_latest\.setFixedWidth\()([0-9]+)(\))")
    chat = re.compile(
        r"(^QWidget#chatPage,[^\n{]+\{ background: )(#[0-9a-fA-F]{6})(; \}$)",
        re.MULTILINE,
    )
    surface = re.compile(
        r"^QWidget#chatContent,[^\n{]+\{ background: (#[0-9a-fA-F]{6}); \}$",
        re.MULTILINE,
    )
    widths, chats, surfaces = width.findall(view), chat.findall(theme), surface.findall(theme)
    if len(widths) != 1 or len(chats) != 1 or len(surfaces) != 1:
        raise ValueError("Jump to latest source layout is ambiguous")

    if int(widths[0][1]) >= 200:
        view = width.sub(lambda match: match[1] + "144" + match[3], view)
    theme = chat.sub(lambda match: match[1] + surfaces[0] + match[3], theme)
    return view, theme
