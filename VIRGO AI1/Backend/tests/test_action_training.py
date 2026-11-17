import json

import numpy as np
import pytest

from virgo.capabilities.learning.action_training import (
    activate, dataset_status, predict_active, prepare_dataset, review_candidate,
    rollback, train_and_evaluate,
)
from virgo.capabilities.tools.desktop_actions import execute_action


def test_review_train_heldout_improvement_and_rollback(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    reviews = tmp_path / "reviews.jsonl"
    artifacts = tmp_path / "artifacts"
    labels = ["search_web", "open_website", "browser_read", "browser_click",
              "browser_fill", "browser_back", "open_app", "find_apps"]
    train_words = ["lookup", "navigate", "inspect", "press", "enter", "return", "launch", "locate"]
    heldout_words = ["discover", "visit", "examine", "select", "populate", "previous", "start", "identify"]
    examples = [(f"{word} sample one", label) for word, label in zip(train_words, labels)]
    examples += [(f"{word} sample two", label) for word, label in zip(train_words, labels)]
    examples += [("lookup sample three", "search_web")]
    examples += [(f"{word} novel task", label) for word, label in zip(heldout_words, labels)]
    mapping = {word: index for index, word in enumerate(train_words)}
    mapping.update({word: index for index, word in enumerate(heldout_words)})

    class FakeNeuralEmbedder:
        model_sha256 = "synthetic-test-encoder"

        def encode(self, texts):
            vectors = []
            for text in texts:
                word = text.split()[0]
                vector = np.zeros(len(labels), dtype=np.float32)
                vector[mapping[word]] = 1.0
                vectors.append(vector)
            return np.asarray(vectors)

    embedder = FakeNeuralEmbedder()
    candidates.write_text("".join(json.dumps({"candidate_id": str(index), "action": action}) + "\n"
                                  for index, (_, action) in enumerate(examples)), encoding="utf-8")
    for index, (instruction, _) in enumerate(examples):
        review_candidate(candidates, reviews, str(index), approved=True,
                         instruction=instruction, split="train" if index < 17 else "heldout")
    assert len(prepare_dataset(reviews)["heldout"]) == 8
    report = train_and_evaluate(reviews, artifacts, embedder=embedder)
    assert report["heldout_accuracy"] > report["baseline_accuracy"]
    with pytest.raises(PermissionError):
        activate(artifacts, report["version"], authorized=False)
    assert activate(artifacts, report["version"], authorized=True) == report["version"]
    assert predict_active(artifacts, "discover novel task", embedder=embedder) == "search_web"
    assert rollback(artifacts, authorized=True) is None
    assert not (artifacts / "active.json").exists()
    with pytest.raises(ValueError, match="No approved"):
        predict_active(artifacts, "discover novel task", embedder=embedder)


def test_review_rejects_secret(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidates.write_text('{"candidate_id":"1","action":"search_web"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        review_candidate(candidates, tmp_path / "reviews.jsonl", "1", approved=True,
                         instruction="search password 123456", split="train")


def test_legacy_candidate_can_be_reviewed(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidates.write_text('{"action":"search_web"}\n', encoding="utf-8")
    row = review_candidate(candidates, tmp_path / "reviews.jsonl", "legacy-0",
                           approved=True, instruction="search weather online", split="train")
    assert row["candidate_id"] == "legacy-0"


def test_app_lookup_creates_review_candidate(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    execute_action("find_apps", {"query": "unlikely-app-name"},
                   instruction="find the installed app")
    rows = (tmp_path / "learning" / "action_candidates.jsonl").read_text(encoding="utf-8")
    assert json.loads(rows.splitlines()[-1])["action"] == "find_apps"


def test_status_reports_real_dataset_gap(tmp_path):
    status = dataset_status(tmp_path / "candidates.jsonl", tmp_path / "reviews.jsonl")
    assert status["remaining_total"] == 25
    assert status["remaining_train"] == 16
    assert status["remaining_heldout"] == 8
