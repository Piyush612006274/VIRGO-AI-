from contextlib import closing
import sqlite3
from unittest.mock import Mock

import pytest

from virgo.application.conversation.orchestrator import ConversationOrchestrator
from virgo.application.state_store import ApplicationStateStore
from virgo.contracts.models import ConversationInput, ConversationInputSource
from virgo.infrastructure.events import EventDispatcher
from virgo.slm.local_skills import LocalSkills


@pytest.fixture
def installed(monkeypatch):
    lookup = Mock(return_value=({"name": "app", "kind": "exe"}, None))
    monkeypatch.setattr("virgo.slm.local_skills.resolve_app", lookup)
    return lookup


def test_orchestrator_learns_from_speech_and_persists_across_restart(tmp_path, installed, monkeypatch):
    execute = Mock(return_value={"ok": True})
    monkeypatch.setattr("virgo.capabilities.tools.desktop_actions.execute_action", execute)

    def new_assistant():
        dispatcher = EventDispatcher()
        return ConversationOrchestrator(
            None, dispatcher, ApplicationStateStore(dispatcher), skill_directory=tmp_path
        )

    def turn(assistant, text):
        answer = assistant.run(
            ConversationInput(text=text, source=ConversationInputSource.STT),
            model="virgo-slm-smollm2-135m",
        )
        assert answer.provider == "virgo-local-action"
        return answer.assistant_text

    assistant = new_assistant()
    assert "seekhun" in turn(assistant, "Study mode chalao.")
    assert "Kaun se apps" in turn(assistant, "जी हाँ।")
    assert not list(tmp_path.iterdir())
    assert "seekh liya" in turn(assistant, "नोटपैड और कैलकुलेटर खोलो।")
    assert [call.args[0] for call in installed.call_args_list] == ["notepad", "calculator"]
    execute.assert_not_called()
    assert "launch request" in turn(new_assistant(), "run study mode")
    assert [call.args for call in execute.call_args_list] == [
        ("open_app", {"app": "notepad"}), ("open_app", {"app": "calculator"})
    ]


@pytest.mark.parametrize("yes", ["Haa!", "ha", "han", "haan", "yes", "हाँ", "हां", "जी हाँ"])
def test_direct_routine_learns_on_yes_and_stops_on_failed_step(tmp_path, installed, yes):
    skills = LocalSkills(tmp_path)
    execute = Mock(return_value={"ok": False})
    assert "seekhun" in skills.respond("Open Notepad and Calculator", "a", execute)
    installed.assert_not_called()
    assert "seekh liya" in skills.respond(yes, "a", execute)
    execute.assert_not_called()
    assert "fail" in skills.respond("Notepad aur calculator kholo", "a", execute)
    execute.assert_called_once()


def test_new_turn_cancel_timeout_or_session_change_cannot_approve(tmp_path, installed, monkeypatch):
    skills = LocalSkills(tmp_path)
    execute = Mock()
    monkeypatch.setattr("virgo.slm.local_skills.monotonic", lambda: 100)
    for reply, session in [("no", "a"), ("yes", "b"), ("Why?", "a"), ("Haan, but don't save", "a")]:
        skills.respond("Open notepad and calculator", "a", execute)
        skills.respond(reply, session, execute)
        assert skills.respond("yes", "a", execute) is None
    skills.respond("Open Notepad and Calculator", "a", execute)
    monkeypatch.setattr("virgo.slm.local_skills.monotonic", lambda: 500)
    assert skills.respond("yes", "a", execute) is None
    assert not list(tmp_path.iterdir())
    installed.assert_not_called()
    execute.assert_not_called()


def test_unsupported_request_only_teaches_app_setup(tmp_path, installed):
    skills = LocalSkills(tmp_path)
    execute = Mock(return_value={"ok": True})
    assert "sirf apps" in skills.respond("Video edit karo", None, execute)
    skills.respond("haan", None, execute)
    assert "seekh liya" in skills.respond("open paint", None, execute)
    assert "nahi kar sakti" in skills.respond("Video edit karo", None, execute)
    execute.assert_not_called()
    assert "launch request" in skills.respond("run edit mode", None, execute)
    assert execute.call_args.args == ("open_app", {"app": "paint"})


def test_refuses_non_app_steps_and_does_not_intercept_questions(tmp_path, installed):
    skills = LocalSkills(tmp_path)
    execute = Mock()
    for value in (
        "How do I open Brave?", "How to edit a video", "Can you run a test?", "Kya haal hai",
        "Edit this sentence please", "start Brave", "Calculator kholo", "Open https://example.com",
        r'open "D:\project" in vscode',
    ):
        assert skills.respond(value, None, execute) is None
    for bad in ("open notepad and delete files", "open cmd", "open chrome; start x", "open a.bat"):
        skills.respond("run study mode", None, execute)
        skills.respond("haan", None, execute)
        assert "Kuch save ya run nahi hua" in skills.respond(bad, None, execute)
    execute.assert_not_called()
    installed.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_unavailable_and_tampered_steps_are_not_run(tmp_path, installed):
    skills = LocalSkills(tmp_path)
    execute = Mock()
    installed.side_effect = [({"name": "notepad"}, None), (None, {"message": "not found"})]
    skills.respond("open notepad and calculator", None, execute)
    assert "verify nahi hua" in skills.respond("haan", None, execute)
    assert not list(tmp_path.iterdir())
    installed.side_effect = None
    skills.respond("open notepad and calculator", None, execute)
    skills.respond("haan", None, execute)
    with closing(sqlite3.connect(tmp_path / "app_routines.sqlite3")) as db, db:
        db.execute("UPDATE routines SET apps = ?", ('["cmd"]',))
    assert "verify nahi" in skills.respond("open notepad and calculator", None, execute)
    execute.assert_not_called()
