import json
import sqlite3

import pytest

from virgo.capabilities.learning.conversation_training import (
    collect_examples,
    rollback_to_previous,
    train_conversation_adapter,
)


def test_collect_examples_requires_approved_train_split_and_ignores_chat_history(tmp_path):
    review_log = tmp_path / "conversation_reviews.jsonl"
    rows = [
        {"example_id": "approved", "review_status": "approved", "split": "train",
         "prompt": "Plan a task", "answer": "Start with the goal and list the steps."},
        {"example_id": "pending", "review_status": "pending", "split": "train",
         "prompt": "Explain Python", "answer": "Python is a programming language."},
        {"example_id": "evaluation", "review_status": "approved", "split": "evaluation",
         "prompt": "Explain loops", "answer": "A loop repeats a block of code."},
        {"example_id": "private", "review_status": "approved", "split": "train",
         "prompt": "My email is piyush@example.com", "answer": "Private data."},
    ]
    review_log.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    sessions = tmp_path / "sessions.sqlite3"
    with sqlite3.connect(sessions) as database:
        database.execute(
            "CREATE TABLE messages (session_id TEXT, sequence INTEGER, role TEXT, text TEXT)"
        )
        database.executemany(
            "INSERT INTO messages VALUES (?, ?, ?, ?)",
            [("a", 1, "user", "Raw chat"), ("a", 2, "assistant", "Never train me")],
        )

    assert collect_examples([review_log], sessions) == [
        ("Plan a task", "Start with the goal and list the steps.")
    ]


def test_training_refuses_missing_reviewed_split_before_touching_model(tmp_path):
    data_root = tmp_path / "learning" / "conversation_adapter"
    review_log = tmp_path / "conversation_reviews.jsonl"
    review_log.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="approved training examples"):
        train_conversation_adapter(tmp_path / "model", data_root, [review_log])
    assert not data_root.exists()


def test_rollback_restores_previous_version_and_records_history(tmp_path):
    data_root = tmp_path / "conversation_adapter"
    previous = data_root / "versions" / "previous" / "adapter.safetensors"
    current = data_root / "versions" / "current" / "adapter.safetensors"
    previous.parent.mkdir(parents=True)
    current.parent.mkdir(parents=True)
    previous.write_bytes(b"previous weights")
    current.write_bytes(b"current weights")
    (data_root / "adapter.safetensors").write_bytes(b"current weights")
    (data_root / "active.json").write_text(json.dumps({
        "version_id": "current", "previous_version_id": "previous"
    }), encoding="utf-8")

    event = rollback_to_previous(data_root)

    assert event["version_id"] == "previous"
    assert (data_root / "adapter.safetensors").read_bytes() == b"previous weights"
    assert json.loads((data_root / "active.json").read_text(encoding="utf-8"))["version_id"] == "previous"
    history = (data_root / "history.jsonl").read_text(encoding="utf-8")
    assert '"status": "rollback"' in history
