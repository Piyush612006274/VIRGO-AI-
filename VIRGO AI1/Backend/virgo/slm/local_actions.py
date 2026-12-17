"""Small, explicit local actions for typed SLM chat."""
import re

from virgo.capabilities.tools.local_voice_commands import APP_ALIASES


def requested_app(text: str) -> str | None:
    """Recognize only a complete, unambiguous request to launch one known app."""
    value = " ".join(text.casefold().strip().rstrip(".!?").split())
    for alias, app in sorted(APP_ALIASES.items(), key=lambda pair: -len(pair[0])):
        escaped = re.escape(alias)
        if re.fullmatch(rf"(?:open|launch|start)\s+{escaped}", value) or re.fullmatch(
            rf"{escaped}\s+(?:kholo|khol do|open karo|खोलो|खोल दो|ओपन करो)", value
        ):
            return app
    return None


def execute_requested_app(text: str, execute) -> str | None:
    app = requested_app(text)
    if app is None:
        return None
    result = execute("open_app", {"app": app}, instruction=text)
    if result.get("ok"):
        return f"{app} ke liye launch request bhej di hai."
    return str(result.get("message") or f"{app} launch nahi ho saka.")


def execute_requested_website(text: str, execute) -> str | None:
    """Open only an explicitly supplied HTTP(S) URL in the specified browser."""
    value = text.strip()
    match = re.fullmatch(
        r"(?i)(?:open|kholo)\s+(https?://[^\s]+)(?:\s+(?:in|mein)\s+(brave|edge|chrome))?",
        value,
    )
    if match is None:
        return None
    url, browser = match.group(1), (match.group(2) or "default").lower()
    result = execute("open_website", {"url": url, "browser": browser}, instruction=text)
    if result.get("ok"):
        return "Website kholne ki request bhej di hai."
    return str(result.get("message") or "Website open nahi ho saki.")


def execute_requested_vscode_path(text: str, execute) -> str | None:
    """Open an explicitly named absolute Windows file or folder path."""
    match = re.fullmatch(r'(?i)open\s+"?([a-z]:\\[^"\r\n]+?)"?\s+in\s+(?:vs\s*code|vscode)', text.strip())
    if match is None:
        return None
    result = execute("open_path_in_vscode", {"path": match.group(1)}, instruction=text)
    if result.get("ok"):
        return "VS Code ke liye file ya folder kholne ki request bhej di hai."
    return str(result.get("message") or "VS Code mein path open nahi ho saka.")
