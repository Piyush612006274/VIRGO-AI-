"""Reviewed action-intent learning with local ONNX embeddings and strict gating."""

from __future__ import annotations

import json
import math
import os
import re
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from virgo.capabilities.learning.onnx_embedder import load_embedder

ALLOWED_ACTIONS = {"search_web", "open_website", "browser_read", "browser_click",
                   "browser_fill", "browser_back", "open_app", "find_apps"}
SENSITIVE = re.compile(r"(?i)password|passcode|otp|one.time.code|secret|api.key|bearer\s+\S+|\b\d{6}\b")


def _grams(text):
    value = " " + re.sub(r"\s+", " ", text.lower().strip()) + " "
    return Counter(value[i:i + 3] for i in range(max(0, len(value) - 2)))


def _read_jsonl(path):
    if not Path(path).is_file():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def dataset_status(candidates_path, reviews_path):
    candidates = _read_jsonl(candidates_path)
    approved = [row for row in _read_jsonl(reviews_path)
                if row.get("review_status") == "approved"]
    counts = {split: Counter(row.get("action") for row in approved
                             if row.get("split") == split) for split in ("train", "heldout")}
    return {
        "candidate_count": len(candidates), "approved_count": len(approved),
        "train_count": sum(counts["train"].values()),
        "heldout_count": sum(counts["heldout"].values()),
        "remaining_total": max(0, 25 - len(approved)),
        "remaining_train": max(0, 16 - sum(counts["train"].values())),
        "remaining_heldout": max(0, 8 - sum(counts["heldout"].values())),
        "missing_train_actions": sorted(ALLOWED_ACTIONS - set(counts["train"])),
        "missing_heldout_actions": sorted(ALLOWED_ACTIONS - set(counts["heldout"])),
    }


def review_candidate(candidates_path, reviews_path, candidate_id, *, approved, instruction, split):
    """Store a human decision. Approved text must be explicit and non-sensitive."""
    candidates = _read_jsonl(candidates_path)
    matches = [row for index, row in enumerate(candidates)
               if (row.get("candidate_id") or f"legacy-{index}") == candidate_id]
    if len(matches) != 1:
        raise ValueError("Candidate ID is missing or ambiguous")
    if split not in {"train", "heldout"}:
        raise ValueError("Split must be train or heldout")
    if any(row.get("candidate_id") == candidate_id for row in _read_jsonl(reviews_path)):
        raise ValueError("Candidate has already been reviewed")
    action = matches[0].get("action")
    if action not in ALLOWED_ACTIONS:
        raise ValueError("Action is not supported for training")
    if approved and (not isinstance(instruction, str) or not 3 <= len(instruction) <= 500 or SENSITIVE.search(instruction)):
        raise ValueError("Approved instruction is missing or may contain a secret")
    row = {"candidate_id": candidate_id, "review_status": "approved" if approved else "rejected",
           "instruction": instruction if approved else "", "action": action, "split": split,
           "reviewed_at": datetime.now(UTC).isoformat()}
    path = Path(reviews_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def prepare_dataset(reviews_path):
    rows = [row for row in _read_jsonl(reviews_path) if row.get("review_status") == "approved"]
    seen = set()
    result = {"train": [], "heldout": []}
    for row in rows:
        instruction, action, split = row.get("instruction"), row.get("action"), row.get("split")
        if not isinstance(instruction, str) or SENSITIVE.search(instruction) or action not in ALLOWED_ACTIONS or split not in result:
            raise ValueError("Invalid reviewed training row")
        key = instruction.casefold().strip()
        if key in seen:
            raise ValueError("Duplicate instruction or train/heldout leakage")
        seen.add(key)
        result[split].append((instruction, action))
    if len(result["train"]) < 16 or len(result["heldout"]) < 8 or len(seen) < 25:
        raise ValueError("At least 25 approved examples (16 train, 8 held-out) are required")
    labels = {action for _, action in result["train"]}
    heldout_labels = {action for _, action in result["heldout"]}
    if labels != ALLOWED_ACTIONS or heldout_labels != ALLOWED_ACTIONS:
        raise ValueError("Train and held-out examples must cover every allowlisted action")
    return result


def _fit(rows):
    counts = defaultdict(Counter)
    documents = Counter()
    for instruction, action in rows:
        counts[action].update(_grams(instruction))
        documents[action] += 1
    return {"counts": {action: dict(values) for action, values in counts.items()},
            "documents": dict(documents), "vocabulary": len({term for values in counts.values() for term in values})}


def _predict_trigram(model, instruction):
    grams = _grams(instruction)
    vocabulary = model["vocabulary"] or 1
    total_docs = sum(model["documents"].values())
    scores = {}
    for action, weights in model["counts"].items():
        denominator = sum(weights.values()) + vocabulary
        score = math.log(model["documents"][action] / total_docs)
        score += sum(count * math.log((weights.get(gram, 0) + 1) / denominator) for gram, count in grams.items())
        scores[action] = score
    return max(scores, key=scores.get)


def predict(model, instruction, *, embedder=None):
    """Classify by cosine similarity to reviewed neural embedding centroids."""
    import numpy as np

    if model.get("model_type") != "onnx_minilm_centroid_classifier":
        raise ValueError("Unsupported action classifier artifact")
    encoder = embedder or load_embedder(model["embedder_dir"])
    if getattr(encoder, "model_sha256", None) != model["embedder_sha256"]:
        raise ValueError("Action embedder does not match trained classifier")
    vector = encoder.encode([instruction])[0]
    scores = {label: float(np.dot(vector, np.asarray(center, dtype=np.float32)))
              for label, center in model["centroids"].items()}
    return max(scores, key=scores.get)


def train_and_evaluate(reviews_path, artifacts_root, *, embedder_dir=None, embedder=None):
    dataset = prepare_dataset(reviews_path)
    import numpy as np

    embedding_dir = Path(embedder_dir or Path(reviews_path).resolve().parent.parent /
                         "models" / "action-embedder").resolve()
    encoder = embedder or load_embedder(embedding_dir)
    train_vectors = encoder.encode([instruction for instruction, _ in dataset["train"]])
    if len(train_vectors) != len(dataset["train"]):
        raise ValueError("Action embedder returned the wrong number of vectors")
    centroids = {}
    for label in sorted(ALLOWED_ACTIONS):
        rows = [train_vectors[index] for index, (_, action) in enumerate(dataset["train"])
                if action == label]
        center = np.mean(rows, axis=0)
        center /= max(float(np.linalg.norm(center)), 1e-8)
        centroids[label] = center.tolist()
    model = {"model_type": "onnx_minilm_centroid_classifier", "centroids": centroids,
             "embedder_dir": str(embedding_dir),
             "embedder_sha256": encoder.model_sha256}
    heldout = dataset["heldout"]
    majority = Counter(action for _, action in dataset["train"]).most_common(1)[0][0]
    majority_accuracy = sum(action == majority for _, action in heldout) / len(heldout)
    trigram = _fit(dataset["train"])
    trigram_accuracy = sum(_predict_trigram(trigram, instruction) == action
                           for instruction, action in heldout) / len(heldout)
    accuracy = sum(predict(model, instruction, embedder=encoder) == action
                   for instruction, action in heldout) / len(heldout)
    baseline = max(majority_accuracy, trigram_accuracy)
    version = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    folder = Path(artifacts_root) / version
    folder.mkdir(parents=True, exist_ok=False)
    report = {"version": version, "model_type": model["model_type"],
              "train_count": len(dataset["train"]), "heldout_count": len(heldout),
              "baseline_accuracy": baseline, "majority_accuracy": majority_accuracy,
              "trigram_accuracy": trigram_accuracy, "heldout_accuracy": accuracy,
              "embedder_sha256": encoder.model_sha256,
              "improved": accuracy > baseline, "active": False}
    (folder / "model.json").write_text(json.dumps(model), encoding="utf-8")
    (folder / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def activate(artifacts_root, version, *, authorized):
    if not authorized:
        raise PermissionError("Model activation requires explicit authorization")
    root = Path(artifacts_root)
    folder = (root / version).resolve()
    if folder.parent != root.resolve():
        raise ValueError("Invalid artifact version")
    report = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
    if not report.get("improved") or report.get("heldout_count", 0) < 8 or report.get("train_count", 0) < 16:
        raise ValueError("Held-out improvement gate did not pass")
    pointer = root / "active.json"
    previous = json.loads(pointer.read_text(encoding="utf-8"))["version"] if pointer.exists() else None
    pointer.write_text(json.dumps({"version": version, "previous": previous}), encoding="utf-8")
    return version


def rollback(artifacts_root, *, authorized):
    if not authorized:
        raise PermissionError("Model rollback requires explicit authorization")
    pointer = Path(artifacts_root) / "active.json"
    state = json.loads(pointer.read_text(encoding="utf-8"))
    previous = state.get("previous")
    if previous is None:
        pointer.unlink()
    else:
        pointer.write_text(json.dumps({"version": previous, "previous": None}), encoding="utf-8")
    return previous


def predict_active(artifacts_root, instruction, *, embedder=None):
    """Use only a version that passed evaluation and was explicitly activated."""
    root = Path(artifacts_root)
    pointer = root / "active.json"
    if not pointer.is_file():
        raise ValueError("No approved action model is active")
    version = json.loads(pointer.read_text(encoding="utf-8"))["version"]
    folder = (root / version).resolve()
    if folder.parent != root.resolve():
        raise ValueError("Invalid active artifact")
    report = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
    if not report.get("improved"):
        raise ValueError("Active model failed evaluation gate")
    model = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    return predict(model, instruction, embedder=embedder)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Review, train and gate Virgo action intent models")
    parser.add_argument("command", choices=["status", "list", "review", "train", "activate", "rollback", "predict"])
    parser.add_argument("--data-root", default=str(Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "learning"))
    parser.add_argument("--candidate-id")
    parser.add_argument("--split", choices=["train", "heldout"])
    parser.add_argument("--reject", action="store_true")
    parser.add_argument("--version")
    parser.add_argument("--authorize", action="store_true")
    parser.add_argument("--embedder-dir")
    args = parser.parse_args()
    root = Path(args.data_root)
    candidates = root / "action_candidates.jsonl"
    reviews = root / "action_reviews.jsonl"
    artifacts = root / "models"
    if args.command == "status":
        print(json.dumps(dataset_status(candidates, reviews), indent=2))
    elif args.command == "list":
        decided = {row["candidate_id"] for row in _read_jsonl(reviews)}
        for index, row in enumerate(_read_jsonl(candidates)):
            candidate_id = row.get("candidate_id") or f"legacy-{index}"
            if candidate_id not in decided:
                print(candidate_id, row.get("action"), row.get("instruction", "")[:120])
    elif args.command == "review":
        if not args.candidate_id or not args.split:
            parser.error("review requires --candidate-id and --split")
        instruction = "" if args.reject else input("Approved instruction (no credentials): ")
        print(review_candidate(candidates, reviews, args.candidate_id,
                               approved=not args.reject, instruction=instruction, split=args.split)["review_status"])
    elif args.command == "train":
        print(json.dumps(train_and_evaluate(reviews, artifacts,
                                            embedder_dir=args.embedder_dir), indent=2))
    elif args.command == "activate":
        if not args.version:
            parser.error("activate requires --version")
        print(activate(artifacts, args.version, authorized=args.authorize))
    elif args.command == "rollback":
        print(rollback(artifacts, authorized=args.authorize))
    else:
        print(predict_active(artifacts, input("Instruction: ")))


if __name__ == "__main__":
    main()
