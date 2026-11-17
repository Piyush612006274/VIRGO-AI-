"""Conservative offline app-launch commands in Hindi and English."""

from __future__ import annotations

import re


APP_ALIASES = {
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "visual studio code": "visual studio code",
    "वी एस कोड": "visual studio code",
    "वीएस कोड": "visual studio code",
    "विजुअल स्टूडियो कोड": "visual studio code",
    "notepad": "notepad",
    "नोटपैड": "notepad",
    "calculator": "calculator",
    "कैलकुलेटर": "calculator",
    "paint": "paint",
    "पेंट": "paint",
    "explorer": "explorer",
    "file explorer": "explorer",
    "फाइल एक्सप्लोरर": "explorer",
    "brave": "brave",
    "ब्रेव": "brave",
    "chrome": "chrome",
    "क्रोम": "chrome",
    "edge": "edge",
    "एज": "edge",
}

OPEN_VERB = re.compile(r"(?i)(?:\bopen\b|\blaunch\b|\bstart\b|\bkholo\b|\bchalu\s+karo\b|खोलो|खोल\s+दो|चालू\s+करो|ओपन\s+करो)")
QUESTION = re.compile(r"(?i)(?:\bhow\b|\bkaise\b|कैसे|क्यों|\bwhy\b)")


def match_app_launch(text: str) -> str | None:
    """Return a known app only for an explicit imperative launch request."""
    normalized = " ".join(text.strip().casefold().split())
    if not normalized or QUESTION.search(normalized) or not OPEN_VERB.search(normalized):
        return None
    for alias in sorted(APP_ALIASES, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized):
            return APP_ALIASES[alias]
    return None
