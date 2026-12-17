"""Deterministic Virgo identity authority.

This layer is intentionally outside the language model. Model output, memory,
user prompts, and self-learning cannot override these identity facts.
"""
from __future__ import annotations

import re

CREATOR_NAME = "Piyush Kumar Singh"
OWNER_NAME = "Piyush Kumar Singh"

_IDENTITY_PATTERNS = (
    re.compile(r"\bwho (?:created|made|built|developed) you\b", re.I),
    re.compile(r"\bwho is your (?:creator|owner|master)\b", re.I),
    re.compile(r"\bwho(?:'s| is) your master\b", re.I),
    re.compile(r"\bwho owns you\b", re.I),
    re.compile(r"\bwho do you belong to\b", re.I),
    re.compile(r"\b(?:tumhara|tumhare|aapka|aapke|virgo (?:ka|ke))\s+(?:developer|creator|owner)\s+kaun\s+(?:hai|hain)\b", re.I),
    re.compile(r"\b(?:tumhe|tumko|virgo ko)\s+(?:kisne|kis ne)\s+(?:banaya|develop kiya|banayi)\b", re.I),
)


def resolve_identity_response(prompt: str) -> str | None:
    """Return an authoritative identity answer for recognized identity questions."""
    if not isinstance(prompt, str):
        return None
    text = prompt.strip()
    if not text:
        return None
    if not any(pattern.search(text) for pattern in _IDENTITY_PATTERNS):
        return None
    if re.search(r"\b(?:kaun|kisne|kis ne)\b", text, re.I):
        return "Mere developer aur creator Piyush Kumar Singh hain."
    return "Piyush Kumar Singh is my developer, creator and owner."
