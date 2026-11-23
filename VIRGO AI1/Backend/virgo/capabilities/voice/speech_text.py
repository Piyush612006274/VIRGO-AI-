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


def reading_segments(text: str, limit: int = 360) -> tuple[str, ...]:
    """Split long readings at paragraph and sentence boundaries without dropping text."""
    if not 1 <= limit <= 500:
        raise ValueError("Reading segment limit must be between 1 and 500")
    normalized = "\n".join(line.strip() for line in text.splitlines()).strip()
    chunks = []
    for paragraph in re.split(r"\n\s*\n|(?<=॥)\s*\n", normalized):
        paragraph = " ".join(paragraph.split())
        if not paragraph:
            continue
        chunks.extend(speech_segments(paragraph, limit))
    return tuple(chunks)
