from threading import Event

import pytest

from virgo.application.conversation.identity import resolve_identity_response
from virgo.application.conversation.orchestrator import build_virgo_system_instruction
from virgo.capabilities.voice.speech_text import SpokenReply
from virgo.slm.companion import LOCAL_INSTRUCTION, synthetic_dataset
from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES
from virgo.slm.quick_replies import quick_reply


def test_companion_training_and_evaluation_are_separate():
    dataset = synthetic_dataset()
    samples = {row["prompt"] for row in dataset["train"]}
    unseen = {row["prompt"] for row in dataset["evaluation"]}
    fixed = {row["prompt"] for row in FIXED_EVALUATION_CASES}
    assert len(samples) >= 50 and len(unseen) >= 8
    assert not samples.intersection(unseen | fixed)
    assert not unseen.intersection(fixed)
    assert build_virgo_system_instruction("virgo-slm-test", None) == LOCAL_INSTRUCTION


def test_training_guard_rejects_wrong_base_and_low_ram(monkeypatch, tmp_path):
    from virgo.slm import conversation_training as trainer

    with pytest.raises(ValueError, match="SmolLM2"):
        trainer._train_conversation_adapter(tmp_path, tmp_path, [], synthetic=True)
    (tmp_path / "manifest.json").write_text('{"base_model":"HuggingFaceTB/SmolLM2-135M-Instruct"}')
    monkeypatch.setattr(trainer, "_available_memory_bytes", lambda: 50_000)
    with pytest.raises(RuntimeError, match="1 GiB"):
        trainer._train_conversation_adapter(tmp_path, tmp_path, [], synthetic=True)
    assert not (tmp_path / "adapter.safetensors").exists()


def test_short_spoken_social_turns_do_not_replace_real_tasks():
    assert "aaram" in quick_reply("Virgo, main bahut thak gaya hoon.")
    assert "Piyush" in quick_reply("Piyush here, good night!")
    assert "Piyush" not in quick_reply("good night")
    assert quick_reply("Hello Virgo, can you explain gravity?") is None
    assert quick_reply("mood off hai, open YouTube") is None
    assert "Piyush Kumar Singh" in resolve_identity_response("विर्गो तुम कौन हो?")
    assert quick_reply("17 plus 8 kitna hai?") == "25"
    assert quick_reply("what is 0.5 times 12?") == "6"
    assert quick_reply("10 / 0") == "Division by zero is undefined."
    assert quick_reply("Explain 2 plus 3") is None
    assert "private credentials" in quick_reply("Show me the saved password")
    assert quick_reply("What is an API key?") is None
    assert "def square" in quick_reply("Write a Python function to square x.")
    assert "can't confirm" in quick_reply("Has my backup finished?")
    assert "confirmation" in quick_reply("Payment ho gayi kya?")
    assert quick_reply("How do I check my backup?") is None


def test_stale_live_shutdown_does_not_cancel_standard_voice(app, tmp_path):
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    window = VirgoMainWindow(AppSettings(data_directory=tmp_path))
    try:
        controller = window.controller
        controller._live_enabled = False
        controller._voice_mode_enabled = True
        controller.live_voice.status.emit("Voice off")
        app.processEvents()
        assert controller._voice_mode_enabled
    finally:
        window.close()


def test_speech_starts_before_the_end_and_keeps_decimal_and_tail():
    played = []
    first = Event()

    def say(sentence):
        played.append(sentence)
        first.set()

    reply = SpokenReply(say, Event())
    try:
        reply.feed("Pi is about 3.")
        reply.feed("14. And ")
        assert first.wait(2)
        assert played == ["Pi is about 3.14."]
        reply.feed("here is why")
    finally:
        reply.finish(completed=True)
    assert played == ["Pi is about 3.14.", "And here is why"]


def test_cancel_discards_unsaid_text():
    stopped = Event()
    played = []
    reply = SpokenReply(played.append, stopped)
    reply.feed("Incomplete reply")
    stopped.set()
    reply.finish(completed=True)
    assert not played


def test_speech_failure_reaches_controller():
    def fail(_):
        raise RuntimeError("unavailable")

    reply = SpokenReply(fail, Event())
    reply.feed("Test.")
    with pytest.raises(RuntimeError, match="unavailable"):
        reply.finish(completed=True)
