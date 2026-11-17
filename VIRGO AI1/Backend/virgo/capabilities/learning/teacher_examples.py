"""Collect bounded Gemini examples for later review and SLM training."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

_SECRET = re.compile(r"(?i)(api[_ -]?key|password|passcode|otp|secret|bearer\s+\S+|authorization:|\b\d{6}\b)")


def record_teacher_example(prompt: str, answer: str, model: str, *, steps: list[dict] | None = None) -> bool:
    """Store a completed text example locally; never mark it approved for training."""
    if not prompt.strip() or not answer.strip():
        return False
    if len(prompt) > 4000 or len(answer) > 8000 or _SECRET.search(prompt) or _SECRET.search(answer):
        return False
    steps = steps or []
    if len(steps) > 16:
        return False
    serialized_steps = json.dumps(steps, ensure_ascii=False, default=str)
    if len(serialized_steps) > 16000 or _SECRET.search(serialized_steps):
        return False
    root = Path(os.environ.get("VIRGO_TEACHER_DATA_DIR", "data/learning"))
    root.mkdir(parents=True, exist_ok=True)
    row = {
        "example_id": uuid.uuid4().hex,
        "created_at": datetime.now(UTC).isoformat(),
        "teacher": "gemini",
        "model": model,
        "prompt": prompt,
        "answer": answer,
        "steps": steps,
        "review_status": "pending",
    }
    with (root / "teacher_candidates.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return True
