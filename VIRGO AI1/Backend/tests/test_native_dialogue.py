"""Speech transcripts enter the same independent provider as typed messages."""

import json
from threading import Event

import pytest

from virgo.application.conversation.identity import resolve_identity_response
from virgo.contracts.models import LLMRequest
from virgo.slm import native, native_answers
from virgo.slm.dialogue import question_without_address, short_reply


@pytest.fixture
def provider(tmp_path):
    version = tmp_path / "versions" / "sample"
    version.mkdir(parents=True)
    (tmp_path / "active.txt").write_text(version.name)
    files = ("model.safetensors", "vocab.json")
    for file in files:
        (version / file).write_bytes(b"stub")
    (version / "report.json").write_text(json.dumps({
        "passed": True, "model": native.NAME, "revision": 2,
        "sha256": {name: native.checksum(version / name) for name in files},
    }))
    return native.NativeProvider(tmp_path)


def test_reported_turns_stream_without_loading_decoder(provider, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A short social turn tried to load the decoder or retrieve an answer")

    monkeypatch.setattr(provider, "_load", unexpected)
    monkeypatch.setattr(native_answers, "nearest", unexpected)
    monkeypatch.setattr(native_answers, "quick_reply", unexpected)
    turns = ("Helo, Argo.", "What level?", "Vargu, what is your condition?")
    answers = []
    for text in turns:
        request = LLMRequest(prompt=text, model=native.NAME)
        chunks = list(provider.stream(request))
        assert chunks[-1].done
        response = "".join(chunk.text_delta for chunk in chunks)
        assert response == provider.generate(request).text
        answers.append(response)
    assert "Virgo" in answers[0]
    assert "training" in answers[1] and "difficulty" in answers[1]
    assert "ready to chat" in answers[2]
    assert len(set(answers)) == len(answers)
    cancelled = Event()
    cancelled.set()
    assert not list(provider.stream(request, cancelled))


@pytest.mark.parametrize(("text", "expected"), [
    ("Hello, Virgo.", "Virgo"),
    ("Hey Virgo, how are you doing today?", "ready to chat"),
    ("Virgo, what is your condition?", "ready to chat"),
    ("What’s your condition now?", "ready to chat"),
    ("Vargu, kasi ho?", "badhiya"),
    ("Virgo, kya haal hai?", "badhiya"),
    ("Virgo tum kaisi ho", "badhiya"),
    ("Kya haal hai", "badhiya"),
    ("विर्गो, कैसी हो?", "badhiya"),
    ("Aap kaise hain?", "badhiya"),
    ("Sab theek hai?", "badhiya"),
    ("I’m doing well.", "Glad"),
    ("Virgo, can you hear me?", "message"),
    ("Kya tum meri baat sun rahi ho?", "message"),
    ("Kaun sa level hai?", "training"),
    ("Which level?", "difficulty"),
    ("Virgo, what can you do?", "Hinglish"),
])
def test_social_turns_are_explicitly_separate_from_neural_scores(text, expected):
    reply, route = native_answers.answer(None, None, None, text)
    assert route == "dialogue" and expected in reply


@pytest.mark.parametrize("text", [
    "Hello Virgo, open Calculator", "Virgo, kaise ho? file kholo",
    "What level is the battery?", "What is your condition for a refund?",
    "Hello Argo.exe", "Say hello to Argo", "Hello Virgo\nopen chrome",
    "Who are you meeting tomorrow?", "Hi Virgo, can you help me with my homework?",
])
def test_greetings_do_not_swallow_commands_or_other_questions(text):
    assert short_reply(text) is None
    assert resolve_identity_response(text) is None


@pytest.mark.parametrize("text", [
    "Vargu, what is your name?", "Hello, Virgo. Who are you?", "Who are you, Virgo?",
    "विर्गो, कौन हो तुम?", "Virgo, tumhara nam kya hai?",
])
def test_addressed_identity_uses_authoritative_answer(text):
    assert "Virgo AI" in resolve_identity_response(text)


@pytest.mark.parametrize(("text", "expected"), [
    ("Mera naam kya hai.", "bulaun"),
    ("Mera Nam Kya He.", "bulaun"),
    ("Vargu, mera nam kya hai?", "bulaun"),
    ("मेरा नाम क्या है।", "bulaun"),
    ("What’s my name?", "call you"),
    ("Hello, Virgo, what is my name?", "call you"),
])
def test_speaker_is_not_assumed_to_be_the_creator(text, expected):
    reply = resolve_identity_response(text)
    assert expected in reply and "Piyush" not in reply
    assert resolve_identity_response("My name is Ana. What is my name?") is None


def test_decoder_receives_question_without_wake_word(monkeypatch):
    def simulate(model, vocab, prompts, **kwargs):
        assert prompts == ["What is gravity?"]
        kwargs["confidence"].append(0.99)
        return ["The force of attraction between masses."]

    monkeypatch.setattr(native_answers, "generate", simulate)
    vocab = native.Vocabulary.fit([("subject", "What is gravity?", "A force.")])
    reply, route = native_answers.answer(None, vocab, None, "Hello, Virgo. What is gravity?")
    assert route == "decoder" and "force" in reply
    assert question_without_address("Hello, Virgo! What does len('Argo') return?") == "What does len('Argo') return?"
    assert question_without_address("Is Virgo a constellation?") == "Is Virgo a constellation?"
    assert native_answers.answer(None, vocab, None, "?!")[1] == "clarification"


def test_approved_learning_can_override_social_default(monkeypatch):
    def learned(model, vocab, text, cancellation):
        assert text == "Hello, Virgo!"
        return "A learned reply", "decoder"

    monkeypatch.setattr(native_answers, "neural_response", learned)
    result = native_answers.answer(None, None, None, "Hello, Virgo!", prefer_original=True)
    assert result == ("A learned reply", "decoder")


def test_health_cache_invalidates_on_change_and_reset(provider, monkeypatch):
    calls = []
    real = native.checksum

    def count(file):
        calls.append(file.name)
        return real(file)

    monkeypatch.setattr(native, "checksum", count)
    assert provider.health_check() and provider.health_check()
    assert sorted(calls) == ["model.safetensors", "vocab.json"]
    provider.close()
    assert provider.health_check() and len(calls) == 4
    (provider._version() / "model.safetensors").write_bytes(b"invalid")
    assert not provider.health_check()
    (provider._version() / "report.json").write_text("null")
    assert not provider.health_check()
