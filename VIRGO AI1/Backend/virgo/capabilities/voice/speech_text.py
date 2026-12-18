"""Bound speech requests without dropping text from longer answers."""

import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Callable


_ASSISTANT_ADDRESS = re.compile(
    r"(?:(?P<greeting>hello|helo|hallo|hi|hey|namaste|हेलो|हैलो|नमस्ते)[,.! ]+)?"
    r"(?:virgo|virgu|vergo|virago|vargo|vargu|wargo|wago|argo|विर्गो|वर्गो|वर्गु|विरगो)"
    r"(?P<separator>[,.!?। ]*)(?P<rest>.*)",
    re.IGNORECASE,
)
_SOCIAL_TURN = re.compile(
    r"(?:how (?:are you|are things|do you feel)|how's it going|what(?: is|'s) your "
    r"(?:condition|name|status)|who are you|what(?: is|'s) my name|can you hear me|"
    r"(?:(?:tum|aap) )?(?:kaisi|kaise) (?:ho|hain)|kya haal hai|"
    r"(?:mera|tumhara|aapka) naa?m kya hai|कैसी हो|कैसे हो|क्या हाल है|"
    r"(?:मेरा|तुम्हारा|आपका) नाम क्या है)[.!?।]*",
    re.IGNORECASE,
)


def _romanized_check_in(text: str) -> str:
    text = re.sub(r"^kas+i *ho(?=[?.!]*$)", "kaisi ho", text, flags=re.I)
    return re.sub(
        r"^(mera|tumhara|aapka) naa?m (?:ki?ya ?h[ae]i?|kiyahi)(?=[?.!]*$)",
        r"\1 naam kya hai",
        text,
        flags=re.I,
    )


def normalize_voice_turn(text: str) -> str:
    """Repair likely ASR spelling of a direct greeting or check-in only.

    Keep literal names in file requests, quoted strings and ordinary dictation.
    Never infer a command, consent, user identity or a missing question.
    """
    if len(text) > 120 or "\n" in text:
        return text
    match = _ASSISTANT_ADDRESS.fullmatch(text.strip())
    if not match:
        return _romanized_check_in(text)
    greeting, separator, rest = match.group("greeting", "separator", "rest")
    if not (greeting or rest) or (rest and not separator):
        return text
    rest = _romanized_check_in(rest)
    if rest and not _SOCIAL_TURN.fullmatch(rest):
        return text
    if greeting and greeting.casefold() in ("helo", "hallo"):
        greeting = "Hello"
    address = f"{greeting}, Virgo" if greeting else "Virgo"
    return f"{address}, {rest}" if rest else address + separator.rstrip()


class SpokenReply:
    """Play complete sentences in order while the local model is still writing."""

    def __init__(self, say: Callable[[str], None], cancelled: Event):
        self._say = say
        self._cancelled = cancelled
        self._pending = ""
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="virgo-speech")
        self._jobs = []

    def _play(self, sentence: str) -> None:
        if not self._cancelled.is_set():
            self._say(sentence)

    def feed(self, delta: str) -> None:
        if self._cancelled.is_set():
            return
        self._pending += delta
        # Wait for whitespace after punctuation so 3.14 and file names survive
        # token boundaries. Bound long sentences without speaking partial words.
        match = re.search(r"(?<=[.!?।])\s+", self._pending)
        while match or len(self._pending) > 420:
            end = match.end() if match else max(0, self._pending.rfind(" ", 0, 421)) or 420
            self._enqueue(self._pending[:end])
            self._pending = self._pending[end:].lstrip()
            match = re.search(r"(?<=[.!?।])\s+", self._pending)

    def _enqueue(self, text: str) -> None:
        for part in speech_segments(text):
            self._jobs.append(self._pool.submit(self._play, part))

    def finish(self, *, completed: bool) -> None:
        if completed and not self._cancelled.is_set():
            self._enqueue(self._pending)
        else:
            self._cancelled.set()
        self._pool.shutdown(wait=True, cancel_futures=self._cancelled.is_set())
        if completed:
            for job in self._jobs:
                if not job.cancelled():
                    job.result()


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
