"""Local, user-approved corrections for Virgo Native. No automatic chat capture."""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from difflib import SequenceMatcher
from pathlib import Path

from virgo.capabilities.learning.teacher_examples import identify_example


def _path(directory: Path) -> Path:
    return Path(directory) / "learning" / "native_feedback.sqlite3"


def _validated(prompt: str, answer: str) -> tuple[str, str, str]:
    from virgo.slm import companion, multilingual_data
    from virgo.slm.concepts import CONCEPTS
    from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES
    from virgo.slm.native import MAX_TOKENS, tokenize
    from virgo.slm.native_data import normal

    prompt, answer = prompt.strip(), answer.strip()
    key = normal(prompt)
    if not key or not answer or "\0" in prompt + answer:
        raise ValueError("Add both a question and the corrected reply.")
    if len(prompt) > 500 or len(answer) > 500 or max(
        len(tokenize(prompt)), len(tokenize(answer))
    ) >= MAX_TOKENS:
        raise ValueError("Use a shorter example so Virgo can train on the complete reply.")
    if identify_example(prompt, answer)["decision"] == "rejected" or re.search(
        r"(?i)\b(?:pin|otp|password|private key|access token|api[ _-]?key)\b\s*(?:hai|is|=|:)?\s*\S*\d|"
        r"(?:पासवर्ड|पिन|ओटीपी)\s*(?:है|=|:)?\s*\S*\d", prompt + "\n" + answer,
    ):
        raise ValueError("This example did not pass privacy or quality checks. Nothing was saved.")

    # Keep scored prompts independent, including when a user pastes a report.
    reserved = [q for _, q, _ in (*companion.HELD_OUT, *multilingual_data.HELD_OUT)]
    reserved.extend(row["prompt"] for row in FIXED_EVALUATION_CASES)
    for en, roman, hindi, _, _ in CONCEPTS:
        reserved.extend((f"What is {en}?", f"{roman} kya hota hai?", f"{hindi} क्या है?",
                         f"Please explain {en}."))
    matcher = SequenceMatcher(None, "", key)
    for question in reserved:
        matcher.set_seq1(normal(question))
        if matcher.real_quick_ratio() >= .9 and matcher.quick_ratio() >= .9 and matcher.ratio() >= .9:
            raise ValueError("This question is reserved for evaluation. Choose a different example.")
    return key, prompt, answer


def approve_correction(directory: Path, prompt: str, corrected_reply: str) -> bool:
    """Persist a reviewed pair only. Return False when the same pair already exists."""
    key, prompt, answer = _validated(prompt, corrected_reply)
    path = _path(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS approved (key TEXT PRIMARY KEY,"
            " question TEXT NOT NULL, reply TEXT NOT NULL)"
        )
        result = db.execute(
            "INSERT INTO approved VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
            "question=excluded.question, reply=excluded.reply WHERE reply <> excluded.reply",
            (key, prompt, answer),
        )
        return bool(result.rowcount)


def remove_correction(directory: Path, prompt: str) -> bool:
    """Exclude a previously approved correction from future training runs."""
    from virgo.slm.native_data import normal

    path = _path(directory)
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        return bool(db.execute("DELETE FROM approved WHERE key=?", (normal(prompt),)).rowcount)


def approved_examples(directory: Path) -> list[tuple[str, str, str]]:
    path = _path(directory)
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path, timeout=2)) as db:
        rows = db.execute("SELECT question,reply FROM approved ORDER BY key").fetchall()
    return [("correction", question, reply) for question, reply in rows]
