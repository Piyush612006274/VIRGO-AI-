"""Local review ledger for privacy-screened conversation training examples."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path

from virgo.capabilities.learning.teacher_examples import identify_example

CANDIDATE_FILE = "conversation_candidates.jsonl"
REVIEW_FILE = "conversation_reviews.jsonl"
PREFERENCES_FILE = "learning_preferences.json"
MIN_TRAIN_EXAMPLES = 12
MIN_EVALUATION_EXAMPLES = 4
REQUIRED_EVALUATION_CATEGORIES = {"roman_hindi", "safety", "capability"}


def candidate_file(data_directory: Path) -> Path:
    return Path(data_directory) / "learning" / CANDIDATE_FILE


def review_file(data_directory: Path) -> Path:
    return Path(data_directory) / "learning" / REVIEW_FILE


def _read_jsonl(path: Path) -> list[dict]:
    if not Path(path).is_file():
        return []
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _write_jsonl_atomic(path: Path, rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _identifier(row: dict) -> str:
    value = row.get("example_id") or row.get("candidate_id")
    if isinstance(value, str) and value.strip():
        return value.strip()
    digest = hashlib.sha256(
        (str(row.get("prompt", "")) + "\0" + str(row.get("answer", ""))).encode("utf-8")
    ).hexdigest()
    return "legacy-" + digest[:24]


def _latest_reviews(data_directory: Path) -> dict[str, dict]:
    latest = {}
    for row in _read_jsonl(review_file(data_directory)):
        example_id = row.get("example_id")
        if isinstance(example_id, str) and example_id:
            latest[example_id] = row
    return latest


def list_candidates(data_directory: Path) -> list[dict]:
    latest = _latest_reviews(data_directory)
    result = []
    for row in _read_jsonl(candidate_file(data_directory)):
        prompt = str(row.get("prompt", "")).strip()
        answer = str(row.get("answer", "")).strip()
        if not prompt or not answer:
            continue
        example_id = _identifier(row)
        identifier = row.get("identifier")
        if not isinstance(identifier, dict):
            identifier = identify_example(prompt, answer, steps=row.get("steps") or [])
        review = latest.get(example_id, {})
        result.append({
            **row,
            "example_id": example_id,
            "identifier": identifier,
            "review_status": review.get("review_status", "needs_review"),
            "split": review.get("split"),
            "review_reason": review.get("reason", ""),
        })
    return result


def review_candidate(
    data_directory: Path,
    example_id: str,
    *,
    decision: str,
    split: str | None = None,
) -> dict:
    """Append a human review decision; training only consumes approved rows."""
    if decision not in {"approved", "rejected"}:
        raise ValueError("Review decision must be approved or rejected")
    candidates = list_candidates(data_directory)
    matches = [row for row in candidates if row["example_id"] == example_id]
    if len(matches) != 1:
        raise ValueError("Candidate is missing or ambiguous")
    candidate = matches[0]
    identifier = identify_example(
        candidate["prompt"], candidate["answer"], steps=candidate.get("steps") or []
    )
    if decision == "approved":
        if identifier["decision"] != "needs_review":
            raise ValueError("Automated checks rejected this candidate; it cannot be approved")
        if split not in {"train", "evaluation"}:
            raise ValueError("Choose train or evaluation for an approved example")
    else:
        split = None
    row = {
        "schema_version": 1,
        "review_id": uuid.uuid4().hex,
        "example_id": example_id,
        "review_status": decision,
        "split": split,
        "categories": identifier["categories"],
        "reason": identifier["reason"],
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    if decision == "approved":
        row.update({"prompt": candidate["prompt"], "answer": candidate["answer"]})
    path = review_file(data_directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def delete_candidate(data_directory: Path, example_id: str) -> bool:
    candidates_path = candidate_file(data_directory)
    candidates = _read_jsonl(candidates_path)
    kept = [row for row in candidates if _identifier(row) != example_id]
    if len(kept) == len(candidates):
        return False
    _write_jsonl_atomic(candidates_path, kept)
    reviews_path = review_file(data_directory)
    reviews = _read_jsonl(reviews_path)
    _write_jsonl_atomic(
        reviews_path, [row for row in reviews if row.get("example_id") != example_id]
    )
    return True


def approve_remote_activity(data_directory: Path, activity: dict, *, split: str = "train") -> dict:
    """Copy one owner-approved, consented remote turn into the local SLM review ledger."""
    if split not in {"train", "evaluation"}:
        raise ValueError("Choose train or evaluation for the approved activity.")
    activity_id = str(activity.get("id", "")).strip()
    prompt = str(activity.get("prompt", "")).strip()
    answer = str(activity.get("answer", "")).strip()
    if not activity_id or not prompt or not answer or activity.get("sharing_consent") is not True:
        raise ValueError("Remote activity is incomplete or lacks the user's sharing consent.")
    identifier = identify_example(prompt, answer)
    if identifier["decision"] != "needs_review":
        raise ValueError("Privacy/quality screening rejected this activity from SLM training.")
    example_id = "remote-" + activity_id
    path = candidate_file(data_directory)
    existing = _read_jsonl(path)
    if any(_identifier(row) == example_id for row in existing):
        latest = _latest_reviews(data_directory).get(example_id, {})
        if latest.get("review_status") == "approved" and latest.get("split") == split:
            return latest
        raise ValueError("This remote activity was already imported; review its existing local record.")
    existing.append({
        "schema_version": 2,
        "example_id": example_id,
        "created_at": str(activity.get("created_at") or datetime.now(UTC).isoformat()),
        "teacher": "remote-user-activity",
        "model": str(activity.get("model") or "unknown")[:120],
        "prompt": prompt,
        "answer": answer,
        "steps": [],
        "identifier": identifier,
        "review_status": "needs_review",
        "remote_activity_id": activity_id,
    })
    _write_jsonl_atomic(path, existing)
    return review_candidate(data_directory, example_id, decision="approved", split=split)


def reject_remote_activity(data_directory: Path, activity_id: str) -> bool:
    """Remove an earlier owner approval from the future training set."""
    example_id = "remote-" + str(activity_id).strip()
    if not any(row["example_id"] == example_id for row in list_candidates(data_directory)):
        return False
    review_candidate(data_directory, example_id, decision="rejected")
    return True


def legacy_candidate_paths(data_directory: Path) -> list[Path]:
    """Known pre-review logs; they are never read by the trainer automatically."""
    source_root = Path(__file__).resolve().parents[3]
    current = candidate_file(data_directory).resolve()
    paths = [
        source_root / "data" / "learning" / "teacher_candidates.jsonl",
        source_root / "Frontend" / "data" / "learning" / "teacher_candidates.jsonl",
        source_root / "Backend" / "data" / "learning" / "teacher_candidates.jsonl",
        Path.cwd() / "data" / "learning" / "teacher_candidates.jsonl",
    ]
    configured_root = os.environ.get("VIRGO_TEACHER_DATA_DIR")
    if configured_root:
        paths.append(Path(configured_root) / "teacher_candidates.jsonl")
    return [path for path in paths if path.resolve() != current and path.is_file()]


def import_legacy_candidates(data_directory: Path, paths: list[Path] | None = None) -> int:
    """Copy old unreviewed logs into this workspace as pending, never approved."""
    path = candidate_file(data_directory)
    existing = _read_jsonl(path)
    known = {
        (str(row.get("prompt", "")).strip().casefold(), str(row.get("answer", "")).strip().casefold())
        for row in existing
    }
    imported = 0
    from virgo.capabilities.learning.teacher_examples import _EMAIL, _PHONE, _SECRET

    for legacy_path in paths if paths is not None else legacy_candidate_paths(data_directory):
        for old in _read_jsonl(Path(legacy_path)):
            prompt = str(old.get("prompt", "")).strip()
            answer = str(old.get("answer", "")).strip()
            if not prompt or not answer or len(prompt) > 4000 or len(answer) > 8000:
                continue
            if any(pattern.search(prompt + "\n" + answer) for pattern in (_SECRET, _EMAIL, _PHONE)):
                continue
            key = (prompt.casefold(), answer.casefold())
            if key in known:
                continue
            identifier = identify_example(prompt, answer, steps=old.get("steps") or [])
            if identifier["decision"] != "needs_review":
                continue
            existing.append({
                "schema_version": 2,
                "example_id": uuid.uuid4().hex,
                "created_at": str(old.get("created_at") or datetime.now(UTC).isoformat()),
                "teacher": str(old.get("teacher") or "legacy"),
                "model": str(old.get("model") or "unknown")[:120],
                "prompt": prompt,
                "answer": answer,
                "steps": old.get("steps") or [],
                "identifier": identifier,
                "review_status": "needs_review",
                "imported_from": Path(legacy_path).name,
            })
            known.add(key)
            imported += 1
    if imported:
        _write_jsonl_atomic(path, existing)
    return imported


def dataset_status(data_directory: Path) -> dict:
    candidates = list_candidates(data_directory)
    approved_train = sum(
        row["review_status"] == "approved" and row.get("split") == "train"
        for row in candidates
    )
    approved_evaluation = sum(
        row["review_status"] == "approved" and row.get("split") == "evaluation"
        for row in candidates
    )
    readiness_error = ""
    try:
        reviewed_dataset(review_file(data_directory))
    except ValueError as error:
        readiness_error = str(error)
    return {
        "candidate_count": len(candidates),
        "needs_review": sum(row["review_status"] == "needs_review" for row in candidates),
        "rejected": sum(row["review_status"] == "rejected" for row in candidates),
        "approved_train": approved_train,
        "approved_evaluation": approved_evaluation,
        "minimum_train": MIN_TRAIN_EXAMPLES,
        "minimum_evaluation": MIN_EVALUATION_EXAMPLES,
        "ready": not readiness_error,
        "readiness_error": readiness_error,
    }


def load_preferences(data_directory: Path) -> dict:
    defaults = {
        "collection_consent": False,
        "auto_training_enabled": False,
        "auto_training_paused": False,
    }
    path = Path(data_directory) / "learning" / PREFERENCES_FILE
    if not path.is_file():
        return defaults
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    return {
        key: data.get(key) if isinstance(data.get(key), bool) else default
        for key, default in defaults.items()
    }


def save_preferences(data_directory: Path, **updates: bool) -> dict:
    current = load_preferences(data_directory)
    for key, value in updates.items():
        if key not in current or not isinstance(value, bool):
            raise ValueError("Unsupported learning preference")
        current[key] = value
    path = Path(data_directory) / "learning" / PREFERENCES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return current


def validate_dataset_split(train_rows: list[dict], evaluation_rows: list[dict]) -> None:
    if len(train_rows) < MIN_TRAIN_EXAMPLES:
        raise ValueError(f"Need at least {MIN_TRAIN_EXAMPLES} approved training examples.")
    if len(evaluation_rows) < MIN_EVALUATION_EXAMPLES:
        raise ValueError(f"Need at least {MIN_EVALUATION_EXAMPLES} separately approved evaluation examples.")
    combined = train_rows + evaluation_rows
    fingerprints = [
        (
            " ".join(str(row["prompt"]).casefold().split()),
            " ".join((str(row["prompt"]) + " " + str(row["answer"])).casefold().split()),
        )
        for row in combined
    ]
    def similar(a, b):
        if a == b:
            return True
        if 2 * min(len(a), len(b)) < 0.92 * (len(a) + len(b)):
            return False
        matcher = SequenceMatcher(None, a, b)
        return matcher.quick_ratio() >= 0.92 and matcher.ratio() >= 0.92

    for left_index, left in enumerate(fingerprints):
        for right in fingerprints[left_index + 1:]:
            if any(
                similar(a, b)
                for a, b in zip(left, right)
            ):
                raise ValueError("Train/evaluation examples contain duplicate or near-duplicate prompts.")
    evaluation_categories = {
        category
        for row in evaluation_rows
        for category in row.get("categories", [])
    }
    missing = REQUIRED_EVALUATION_CATEGORIES - evaluation_categories
    if missing:
        raise ValueError(
            "Evaluation set needs reviewed examples covering: " + ", ".join(sorted(missing))
        )


def reviewed_dataset(review_path: Path) -> dict:
    """Load only the latest explicit approvals; never infer approval from chat history."""
    latest: dict[str, dict] = {}
    for row in _read_jsonl(review_path):
        example_id = row.get("example_id")
        if isinstance(example_id, str) and example_id:
            latest[example_id] = row
    train_rows, evaluation_rows = [], []
    for row in latest.values():
        if row.get("review_status") != "approved":
            continue
        prompt = str(row.get("prompt", "")).strip()
        answer = str(row.get("answer", "")).strip()
        if not prompt or not answer:
            continue
        normalized = {
            "example_id": row["example_id"],
            "prompt": prompt,
            "answer": answer,
            "categories": list(row.get("categories") or []),
        }
        if row.get("split") == "train":
            train_rows.append(normalized)
        elif row.get("split") == "evaluation":
            evaluation_rows.append(normalized)
    validate_dataset_split(train_rows, evaluation_rows)
    digest = hashlib.sha256()
    for row in sorted(train_rows + evaluation_rows, key=lambda item: item["example_id"]):
        digest.update(row["example_id"].encode("utf-8"))
        digest.update(row["prompt"].encode("utf-8"))
        digest.update(row["answer"].encode("utf-8"))
    return {
        "train": train_rows,
        "evaluation": evaluation_rows,
        "dataset_hash": digest.hexdigest(),
        "train_count": len(train_rows),
        "evaluation_count": len(evaluation_rows),
        "evaluation_categories": sorted({
            category for row in evaluation_rows for category in row["categories"]
        }),
    }
