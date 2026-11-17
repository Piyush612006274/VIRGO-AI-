"""Bound speech requests without dropping text from longer answers."""

import re


def speech_segments(text: str, limit: int = 420) -> tuple[str, ...]:
    if not 1 <= limit <= 500:
        raise ValueError("Speech segment limit must be between 1 and 500")
    text = " ".join(text.split())
    segments = []
    current = ""
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        while len(sentence) > limit:
            if current:
                segments.append(current)
                current = ""
            cut = sentence.rfind(" ", 0, limit + 1)
            if cut <= 0:
                cut = limit
            segments.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if len(current) + len(sentence) + 1 > limit and current:
            segments.append(current)
            current = ""
        current = (current + " " + sentence).strip()
    if current:
        segments.append(current)
    return tuple(segments)
