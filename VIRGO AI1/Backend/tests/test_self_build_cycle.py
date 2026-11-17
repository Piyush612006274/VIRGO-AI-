import json

import pytest

from virgo.capabilities.agents.self_build_cycle import SelfBuildCycle
from virgo.contracts.models import LLMResponse


class FakeProvider:
    def __init__(self, name, content):
        self.provider_name = name
        self.content = content
        self.calls = 0

    def list_models(self):
        return ("test-model",)

    def generate(self, request):
        self.calls += 1
        target = request.prompt.split("Approved target: ", 1)[1].splitlines()[0]
        return LLMResponse(
            text=json.dumps({"target": target, "proposed_content": self.content}),
            model="test-model", provider=self.provider_name, completed=True,
        )


def test_local_first_gemini_fallback_and_human_gate(tmp_path):
    target = tmp_path / "Backend" / "virgo" / "feature.py"
    target.parent.mkdir(parents=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    local = FakeProvider("local", "broken syntax !")
    gemini = FakeProvider("gemini", "VALUE = 2\n")

    def validate(root, relative, content):
        if content.startswith("broken"):
            raise SyntaxError("candidate invalid")
        return ("syntax: passed", "tests: passed")

    cycle = SelfBuildCycle(tmp_path, tmp_path / "memory.json", local, gemini, validate)
    with pytest.raises(PermissionError):
        cycle.prepare("Change value", "Backend/virgo/feature.py", user_requested=False)
    candidate = cycle.prepare("Change value", "Backend/virgo/feature.py", user_requested=True)
    assert local.calls == gemini.calls == 1
    assert candidate.status == "awaiting_user_verification"
    assert candidate.provider == "gemini"
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
    with pytest.raises(PermissionError):
        cycle.accept(user_verified=False)
    cycle.accept(user_verified=True)
    assert target.read_text(encoding="utf-8") == "VALUE = 2\n"


def test_self_build_tries_second_gemini_model_after_unavailable_first(tmp_path):
    from virgo.contracts.errors import ProviderUnavailableError

    target = tmp_path / "Backend" / "virgo" / "feature.py"
    target.parent.mkdir(parents=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    local = FakeProvider("local", "invalid syntax !")

    class FallbackProvider(FakeProvider):
        def list_models(self):
            return ("busy-model", "working-model")

        def generate(self, request):
            if request.model == "busy-model":
                raise ProviderUnavailableError("Gemini request failed (HTTP 503).", source_module=__name__)
            return super().generate(request)

    gemini = FallbackProvider("gemini", "VALUE = 2\n")
    def validate(_root, _relative, content):
        compile(content, "candidate.py", "exec")
        return ("tests: passed",)

    cycle = SelfBuildCycle(tmp_path, tmp_path / "memory.json", local, gemini, validate)
    candidate = cycle.prepare("Change value", "Backend/virgo/feature.py", user_requested=True)
    assert candidate.proposed_content == "VALUE = 2\n"
    assert any("busy-model" in error for error in cycle.last_errors)
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_memory_persists_and_stale_candidate_cannot_apply(tmp_path):
    target = tmp_path / "Backend" / "virgo" / "feature.py"
    target.parent.mkdir(parents=True)
    target.write_text('"""Original capability."""\nVALUE = 1\n', encoding="utf-8")
    memory = tmp_path / "memory.json"
    model = FakeProvider("local", "VALUE = 2\n")
    cycle = SelfBuildCycle(tmp_path, memory, model, model, lambda *_: ("passed",))
    assert cycle.inspect()["files"][0]["description"] == "Original capability."
    target.write_text('"""New capability."""\nVALUE = 1\n', encoding="utf-8")
    assert cycle.inspect()["files"][0]["description"] == "New capability."
    cycle.prepare("Change value", "Backend/virgo/feature.py", user_requested=True)
    target.write_text("VALUE = 3\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Source changed"):
        cycle.accept(user_verified=True)
    with pytest.raises(PermissionError):
        cycle.forget_memory(user_requested=False)
    cycle.forget_memory(user_requested=True)
    assert not memory.exists()


def test_desktop_requires_plan_and_acceptance(app, tmp_path):
    from functools import partial
    from time import monotonic, sleep

    from apps.desktop.controller import DesktopApplicationController
    from apps.desktop.windows.main_window import VirgoMainWindow
    from virgo.infrastructure.config import AppSettings

    root = tmp_path / "project"
    target = root / "Backend" / "virgo" / "feature.py"
    target.parent.mkdir(parents=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    model = FakeProvider("local", "VALUE = 2\n")
    cycle = SelfBuildCycle(root, tmp_path / "memory.json", model, model,
                           lambda *_: ("syntax: passed", "tests: passed"))
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path / "data"),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    controller._self_build = cycle
    view = controller.screens.learning
    try:
        assert not view.self_build_prepare.isEnabled()
        view.self_build_instruction.setText("Fix feature")
        controller.plan_self_build()
        deadline = monotonic() + 5
        while monotonic() < deadline and not view.self_build_target.text():
            app.processEvents()
            sleep(0.01)
        assert view.self_build_target.text() == "Backend/virgo/feature.py"
        assert "Possible source files" in view.self_build_report.toPlainText()
        view.self_build_target.clear()
        assert controller._route_self_build_request("Virgo अपने कोड में feature fix करो")
        deadline = monotonic() + 5
        while monotonic() < deadline and not view.self_build_target.text():
            app.processEvents()
            sleep(0.01)
        assert view.self_build_target.text() == "Backend/virgo/feature.py"
        assert controller._route_self_build_request(
            "Virgo apna code build karo in Backend/virgo/feature.py"
        )
        assert view.self_build_target.text() == "Backend/virgo/feature.py"
        assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
        view.self_build_instruction.setText("Change value to two")
        view.self_build_target.setText("Backend/virgo/feature.py")
        view.self_build_plan.click()
        assert view.self_build_prepare.isEnabled()
        view.self_build_prepare.click()
        deadline = monotonic() + 5
        while monotonic() < deadline and not view.self_build_accept.isEnabled():
            app.processEvents()
            sleep(0.01)
        assert view.self_build_accept.isEnabled()
        assert "verification is pending" in view.self_build_status.text()
        assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
        view.self_build_accept.click()
        assert target.read_text(encoding="utf-8") == "VALUE = 2\n"
    finally:
        window.close()


def test_inspection_tool_reports_only_files_actually_read(tmp_path):
    from virgo.capabilities.tools.desktop_actions import _inspect_virgo_source

    source = tmp_path / "Backend" / "virgo" / "capabilities" / "voice" / "sample.py"
    source.parent.mkdir(parents=True)
    source.write_text('"""Voice capability."""\n', encoding="utf-8")
    memory = tmp_path / "memory.json"
    result = _inspect_virgo_source(tmp_path, memory)
    assert result["ok"] and result["files_read"] == 1
    assert result["capability_areas"] == ["voice"]
    assert result["examples"][0]["description"] == "Voice capability."
    assert memory.exists()


def test_diagnosis_ranks_current_source_without_changing_it(tmp_path):
    voice = tmp_path / "Backend" / "virgo" / "providers" / "llm" / "live_voice.py"
    voice.parent.mkdir(parents=True)
    voice.write_text('"""Live voice audio playback."""\n', encoding="utf-8")
    other = tmp_path / "Backend" / "virgo" / "capabilities" / "browser" / "interactive.py"
    other.parent.mkdir(parents=True)
    other.write_text('"""Browser tabs."""\n', encoding="utf-8")
    model = FakeProvider("local", "")
    cycle = SelfBuildCycle(tmp_path, tmp_path / "memory.json", model, model)
    ranked = cycle.diagnose("Virgo voice जवाब देते देते चुप हो जाती है")
    assert ranked[0]["path"] == "Backend/virgo/providers/llm/live_voice.py"
    assert "live" in ranked[0]["evidence"]
    assert voice.read_text(encoding="utf-8") == '"""Live voice audio playback."""\n'
