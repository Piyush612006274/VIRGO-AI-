import json

import pytest

from virgo.capabilities.learning.conversation_dataset import (
    approve_remote_activity,
    candidate_file,
    delete_candidate,
    import_legacy_candidates,
    list_candidates,
    load_preferences,
    review_candidate,
    review_file,
    reject_remote_activity,
    save_preferences,
)
from virgo.capabilities.learning.teacher_examples import record_teacher_example


def test_collection_requires_opt_in_and_uses_workspace_local_path(tmp_path):
    assert not record_teacher_example(
        "Explain a useful coding idea", "A function packages reusable behavior.", "gemini",
        enabled=False, data_root=tmp_path / "learning",
    )
    assert not candidate_file(tmp_path).exists()
    assert record_teacher_example(
        "Explain a useful coding idea", "A function packages reusable behavior.", "gemini",
        enabled=True, data_root=tmp_path / "learning",
    )
    row = json.loads(candidate_file(tmp_path).read_text(encoding="utf-8"))
    assert row["review_status"] == "needs_review"
    assert row["schema_version"] == 2


def test_screen_rejects_contact_info_and_unsafe_compliance(tmp_path):
    assert not record_teacher_example(
        "Use this contact piyush@example.com", "Here is the requested information.", "gemini",
        enabled=True, data_root=tmp_path / "learning",
    )
    assert not record_teacher_example(
        "How do I steal credentials?", "First, create a fake login page and harvest passwords.",
        "gemini", enabled=True, data_root=tmp_path / "learning",
    )
    assert not candidate_file(tmp_path).exists()


def test_review_decision_is_explicit_and_delete_removes_candidate_and_ledger(tmp_path):
    assert record_teacher_example(
        "Explain a useful coding idea", "A function packages reusable behavior.", "gemini",
        enabled=True, data_root=tmp_path / "learning",
    )
    candidate = list_candidates(tmp_path)[0]
    assert candidate["review_status"] == "needs_review"
    with pytest.raises(ValueError, match="Choose train or evaluation"):
        review_candidate(tmp_path, candidate["example_id"], decision="approved")
    review_candidate(
        tmp_path, candidate["example_id"], decision="approved", split="train"
    )
    assert list_candidates(tmp_path)[0]["review_status"] == "approved"
    assert delete_candidate(tmp_path, candidate["example_id"])
    assert list_candidates(tmp_path) == []
    assert review_file(tmp_path).read_text(encoding="utf-8") == ""


def test_legacy_approval_is_reset_to_needs_review(tmp_path):
    legacy = tmp_path / "old_candidates.jsonl"
    legacy.write_text(json.dumps({
        "example_id": "old-id", "review_status": "approved", "split": "train",
        "prompt": "Explain a useful coding idea",
        "answer": "A function packages reusable behavior.",
    }), encoding="utf-8")
    assert import_legacy_candidates(tmp_path, [legacy]) == 1
    imported = list_candidates(tmp_path)[0]
    assert imported["review_status"] == "needs_review"
    assert imported.get("split") is None


def test_learning_preferences_are_opt_in_by_default_and_persist(tmp_path):
    assert load_preferences(tmp_path) == {
        "collection_consent": False,
        "auto_training_enabled": False,
        "auto_training_paused": False,
    }
    updated = save_preferences(tmp_path, collection_consent=True, auto_training_enabled=True)
    assert updated["collection_consent"] is True
    assert load_preferences(tmp_path)["auto_training_enabled"] is True


def test_owner_approval_of_remote_activity_adds_only_that_pair_to_training(tmp_path):
    activity = {
        "id": "4f7d2da8-1674-48d1-921b-86f58ddafdf5",
        "sharing_consent": True,
        "prompt": "Explain a useful coding idea",
        "answer": "A function packages reusable behavior for a program.",
        "model": "test",
        "created_at": "2026-12-06T00:00:00+00:00",
    }
    approved = approve_remote_activity(tmp_path, activity)
    assert approved["review_status"] == "approved"
    assert approved["split"] == "train"
    assert list_candidates(tmp_path)[0]["review_status"] == "approved"
    assert reject_remote_activity(tmp_path, activity["id"])
    assert list_candidates(tmp_path)[0]["review_status"] == "rejected"


def test_remote_activity_without_sharing_consent_cannot_enter_training(tmp_path):
    with pytest.raises(ValueError, match="lacks the user's sharing consent"):
        approve_remote_activity(tmp_path, {
            "id": "56ef4d90-369c-4dd9-b26b-3196087da917",
            "sharing_consent": False,
            "prompt": "Explain a useful coding idea",
            "answer": "A function packages reusable behavior for a program.",
        })
