import json
import sqlite3

import pytest

from virgo.capabilities.learning.conversation_training import (
    collect_examples,
    train_conversation_adapter,
)


def test_collects_distinct_teacher_and_chat_examples(tmp_path):
    teacher = tmp_path / "teacher_candidates.jsonl"
    teacher.write_text(
        "\n".join(
            json.dumps({
                "teacher": "gemini", "prompt": prompt, "answer": answer,
            })
            for prompt, answer in (
                ("Plan a task", "Start with the goal."),
                ("Plan a task", "Duplicate answer."),
                ("Use this password 123456", "Sensitive answer."),
            )
        ),
        encoding="utf-8",
    )
    sessions = tmp_path / "sessions.sqlite3"
    with sqlite3.connect(sessions) as database:
        database.execute(
            "CREATE TABLE messages (session_id TEXT, sequence INTEGER, role TEXT, text TEXT)"
        )
        database.executemany(
            "INSERT INTO messages VALUES (?, ?, ?, ?)",
            [
                ("a", 1, "user", "Explain Python"),
                ("a", 2, "assistant", "Python is a language."),
                ("a", 3, "user", "Plan a task"),
                ("a", 4, "assistant", "Already in teacher examples."),
                ("a", 5, "user", "My OTP is 123456"),
                ("a", 6, "assistant", "Sensitive answer."),
            ],
        )
    assert collect_examples([teacher], sessions) == [
        ("Plan a task", "Start with the goal."),
        ("Explain Python", "Python is a language."),
    ]


def test_training_waits_for_distinct_examples(tmp_path):
    data_root = tmp_path / "learning" / "conversation_adapter"
    teacher = tmp_path / "teacher_candidates.jsonl"
    teacher.write_text(
        json.dumps({"teacher": "gemini", "prompt": "Hello", "answer": "Hi"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="separate example for evaluation"):
        train_conversation_adapter(tmp_path / "model", data_root, [teacher])
    assert not data_root.exists()
