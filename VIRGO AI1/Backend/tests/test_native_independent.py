"""Verification for the independent revision, using a local checkpoint when present."""
import json
from pathlib import Path
from threading import Event

import pytest

from virgo.slm import native, native_answers
from virgo.slm.native_data import corpus, normal
from virgo.slm.neural_eval import definition_probes, score
from virgo.slm.train_native import train


def test_no_general_questions_in_training():
    training, held, _ = corpus()
    vocab = native.Vocabulary.fit(training)
    questions = {tuple(vocab.question(q)) for _, q, _ in training}
    prompts = {normal(q) for _, q, _ in training}
    assert len(training) >= 4000
    assert len(held) == 39
    assert not any(tuple(vocab.question(q)) in questions for _, q, _ in held)
    assert not any(normal(q) in prompts for q, _ in definition_probes())
    assert not set(normal(a) for _, _, a in held).intersection(normal(a) for _, _, a in training)


def test_exclusive_writer_and_rollback(tmp_path):
    with native.model_writer(tmp_path):
        with pytest.raises(RuntimeError):
            with native.model_writer(tmp_path):
                pytest.fail("Nested writer acquired the lock")
    for version in ("one", "two"):
        directory = tmp_path / "versions" / version
        directory.mkdir(parents=True)
        hashes = {}
        for name in ("model.safetensors", "vocab.json"):
            (directory / name).write_text("test")
            hashes[name] = native.checksum(directory / name)
        (directory / "report.json").write_text(json.dumps(dict(
            model=native.NAME, revision=2, passed=True, sha256=hashes,
        )))
        native.activate(tmp_path, directory)
    assert native.rollback(tmp_path) == "one"
    assert native.rollback(tmp_path) == "two"
    (tmp_path / "versions" / "one" / "model.safetensors").write_bytes(b"bad")
    with pytest.raises(ValueError):
        native.rollback(tmp_path)
    assert (tmp_path / "active.txt").read_text() == "two"


def test_cancel_before_launch_preserves_active(tmp_path):
    from virgo.slm.workspace_train import train as run
    stop = Event()
    stop.set()
    with pytest.raises(InterruptedError):
        run(tmp_path, cancel=stop)
    assert not (tmp_path / "models").exists()
    with pytest.raises(ValueError):
        train(tmp_path, epochs=0)


def test_installed_no_lookup(monkeypatch):
    directory = Path(__file__).resolve().parents[2] / "Database"
    provider = native.NativeProvider(directory / "models" / "virgo-native")
    if not provider.health_check() or provider._verified(provider._version()).get("revision", 1) < 2:
        pytest.skip("Requires an installed second generation checkpoint")

    def forbidden(*args, **kwargs):
        pytest.fail("Neural assessment used an assistant tool or retrieval")

    monkeypatch.setattr(native_answers, "nearest", forbidden)
    monkeypatch.setattr(native_answers, "quick_reply", forbidden)
    monkeypatch.setattr(native_answers, "numeric_answer", forbidden)
    monkeypatch.setattr(native, "predict_addition", forbidden)
    model, vocab, examples = provider._load()
    assert examples is None
    assert not (provider._version() / "examples.json").exists()
    assessment = score(model, vocab, corpus()[1])
    assert assessment["summary"]["definition_matches"] == 270
    assert assessment["summary"]["general_content_matches"] == 39
    for row in assessment["examples"]:
        reply, route = native_answers.answer(model, vocab, examples, row["question"])
        assert route == "decoder" and reply == row["generated"], row["question"]
