from virgo.slm.local_actions import execute_requested_app, execute_requested_website, execute_requested_vscode_path, requested_app


def test_exact_app_request_executes_once_and_reports_launch():
    calls = []
    def execute(name, arguments, **kwargs):
        calls.append((name, arguments))
        return {"ok": True}
    assert "launch request" in execute_requested_app("Brave kholo", execute)
    assert calls == [("open_app", {"app": "brave"})]


def test_questions_and_multi_step_instructions_are_not_launched():
    assert requested_app("How do I open Brave?") is None
    assert requested_app("open Brave and delete my files") is None
    assert requested_app("do not open Brave") is None


def test_launch_failure_is_reported():
    assert execute_requested_app("open brave", lambda *a, **k: {"ok": False, "message": "not found"}) == "not found"


def test_website_launch_uses_requested_browser_and_no_question_action():
    calls = []
    def execute(name, arguments, **kwargs):
        calls.append((name, arguments))
        return {"ok": True}
    assert "request" in execute_requested_website("open https://example.com in brave", execute)
    assert calls == [("open_website", {"url": "https://example.com", "browser": "brave"})]
    assert execute_requested_website("How do I open https://example.com?", execute) is None


def test_vscode_path_is_passed_as_data():
    calls = []
    def execute(name, arguments, **kwargs):
        calls.append((name, arguments))
        return {"ok": True}
    assert execute_requested_vscode_path(r'open "D:\My Folder\gate.py" in vscode', execute)
    assert calls == [("open_path_in_vscode", {"path": r"D:\My Folder\gate.py"})]
    assert execute_requested_vscode_path("open gate.py in vscode", execute) is None


def test_slm_chat_routes_exact_launch_without_cloud(monkeypatch):
    from virgo.application.conversation.orchestrator import ConversationOrchestrator
    from virgo.application.state_store import ApplicationStateStore
    from virgo.contracts.models import ConversationInput
    from virgo.infrastructure.events import EventDispatcher
    import virgo.capabilities.tools.desktop_actions as actions

    calls = []
    monkeypatch.setattr(actions, "execute_action", lambda name, arguments, **kw: calls.append((name, arguments)) or {"ok": True})
    dispatcher = EventDispatcher()
    orchestrator = ConversationOrchestrator(None, dispatcher, ApplicationStateStore(dispatcher))
    result = orchestrator.run(ConversationInput(text="open brave"), model="virgo-slm-test")
    assert calls == [("open_app", {"app": "brave"})]
    assert result.provider == "virgo-local-action"
    assert "launch request" in result.assistant_text
