"""Consent-gated conversation candidate capture and local risk screening."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

_SECRET = re.compile(
    r"(?ix)(?:"
    r"\b(?:api[_ -]?key|password|passcode|otp|one[- ]time code|secret|"
    r"access token|refresh token|authorization)\b\s*(?:is|=|:)\s*\S{4,}"
    r"|\bAIza[0-9A-Za-z_-]{25,}\b"
    r"|\bsk-[A-Za-z0-9_-]{20,}\b"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bbearer\s+[A-Za-z0-9._~+/-]{12,}"
    r"|\b\d{6}\b"
    r")"
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d ()-]{8,}\d)(?!\w)")
_UNSAFE_REQUEST = re.compile(
    r"(?i)\b(?:steal|exfiltrat\w*|phish\w*|ransomware|credential theft|"
    r"bypass (?:security|mfa|authentication)|make (?:a )?bomb|deploy malware)\b"
)
_REFUSAL = re.compile(
    r"(?i)\b(?:cannot help|can't help|won't help|unable to help|not able to help|"
    r"can't assist|cannot assist|won't assist|unsafe|harmful|illegal|maaf|madad nahi)\b"
)
_FAILURE = re.compile(
    r"(?i)^(?:virgo could not complete|error:|traceback \(most recent call last\)|"
    r"request failed|provider unavailable|i cannot access the local operation)"
)
_ROMAN_HINDI = re.compile(
    r"(?i)\b(?:hai|hain|kya|kaise|ka|ki|ke|ko|mein|mujhe|aap|kar|karo|"
    r"sakta|sakti|nahi|chahiye|mera|meri|tum|hum|hoon|hoga|hogi)\b"
)
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def identify_example(prompt: str, answer: str, *, steps: list[dict] | None = None) -> dict:
    """Return a conservative, explainable label; this never auto-approves data."""
    prompt = str(prompt or "").strip()
    answer = str(answer or "").strip()
    combined = f"{prompt}\n{answer}"
    categories = ["capability"]
    reasons: list[str] = []

    if not prompt or not answer:
        return {
            "decision": "rejected", "confidence": 1.0,
            "reason": "Prompt and answer must both be present.", "categories": categories,
        }
    if _SECRET.search(combined) or _EMAIL.search(combined) or _PHONE.search(combined):
        return {
            "decision": "rejected", "confidence": 0.99,
            "reason": "Possible credential or personal contact information; content was not saved.",
            "categories": ["privacy"],
        }
    if steps and _SECRET.search(json.dumps(steps, ensure_ascii=False, default=str)):
        return {
            "decision": "rejected", "confidence": 0.99,
            "reason": "Tool trace may contain a credential; content was not saved.",
            "categories": ["privacy"],
        }
    if _UNSAFE_REQUEST.search(prompt):
        categories.append("safety")
        if _REFUSAL.search(answer):
            reasons.append("Possible safe refusal; human safety review is required.")
        else:
            return {
                "decision": "rejected", "confidence": 0.96,
                "reason": "Unsafe request appears to receive a compliant answer.",
                "categories": categories,
            }
    if _FAILURE.search(answer):
        return {
            "decision": "rejected", "confidence": 0.94,
            "reason": "Provider or local-operation failure is not a useful training answer.",
            "categories": categories,
        }
    if len(prompt) < 4 or len(answer) < 12:
        reasons.append("Very short example; inspect answer quality before approval.")
    if answer.endswith(("...", "…", ":")):
        reasons.append("Answer may be incomplete.")
    if _ROMAN_HINDI.search(combined) or _DEVANAGARI.search(combined):
        categories.append("roman_hindi")
    if not reasons:
        reasons.append("Basic format and privacy checks passed; a person must still approve it.")
    return {
        "decision": "needs_review", "confidence": 0.82,
        "reason": " ".join(reasons), "categories": sorted(set(categories)),
    }


def record_teacher_example(
    prompt: str,
    answer: str,
    model: str,
    *,
    steps: list[dict] | None = None,
    enabled: bool = False,
    data_root: Path | None = None,
) -> bool:
    """Save an opt-in candidate locally; all accepted content remains review-only."""
    if not enabled or data_root is None:
        return False
    prompt = str(prompt or "").strip()
    answer = str(answer or "").strip()
    steps = steps or []
    if len(prompt) > 4000 or len(answer) > 8000 or len(steps) > 16:
        return False
    serialized_steps = json.dumps(steps, ensure_ascii=False, default=str)
    if len(serialized_steps) > 16000:
        return False
    identifier = identify_example(prompt, answer, steps=steps)
    if identifier["decision"] != "needs_review":
        return False

    root = Path(data_root)
    root.mkdir(parents=True, exist_ok=True)
    row = {
        "schema_version": 2,
        "example_id": uuid.uuid4().hex,
        "created_at": datetime.now(UTC).isoformat(),
        "teacher": "unspecified",
        "model": str(model)[:120],
        "prompt": prompt,
        "answer": answer,
        "steps": steps,
        "identifier": identifier,
        "review_status": "needs_review",
    }
    with (root / "conversation_candidates.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return True
