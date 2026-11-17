import json

import pytest

from virgo.application.permissions import PermissionGate
from virgo.capabilities.agents.coding import PersonalCodingExecutor
from virgo.capabilities.creation import SafeWorkspace
from virgo.contracts.errors import ValidationError
from virgo.contracts.models import LLMResponse
from virgo.infrastructure.events import EventDispatcher


class LocalProposal:
    def generate(self, request):
        return LLMResponse(
            text=json.dumps({"target": "hello.py", "proposed_content": "def greeting(name):\n    return f'Hello, {name}!'\n"}),
            model="test-model", provider="test-provider", completed=True,
        )


def test_coding_workspace_edit_diff_and_compile(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "hello.py").write_text("def greeting(name):\n    return name\n", encoding="utf-8")
    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=LocalProposal(), model="test-model",
    )
    result = executor.execute("Update `hello.py` greeting", workspace,
                              personal_permission_granted=True)
    assert result.test_exit_code == 0
    assert result.changed_files == ("hello.py",)
    assert "-    return name" in result.diffs[0]
    assert "Hello" in (workspace / "hello.py").read_text(encoding="utf-8")


def test_coding_repairs_failed_pytest_and_restores_workspace(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "hello.py").write_text("def greeting(name):\n    return name\n", encoding="utf-8")
    (workspace / "test_greeting.py").write_text(
        "from hello import greeting\n\ndef test_greeting():\n    assert greeting('Ada') == 'Hello, Ada!'\n", encoding="utf-8"
    )

    class RepairingProposal:
        calls = 0

        def generate(self, request):
            self.calls += 1
            content = "def greeting(name):\n    return 'wrong'\n" if self.calls == 1 else "def greeting(name):\n    return f'Hello, {name}!'\n"
            return LLMResponse(text=json.dumps({"target": "hello.py", "proposed_content": content}),
                               model="test-model", provider="test-provider", completed=True)

    model = RepairingProposal()
    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=model, model="test-model",
    )
    result = executor.execute("Update `hello.py` greeting", workspace,
                              personal_permission_granted=True, validation_tool="pytest")
    assert model.calls == 2
    assert result.test_exit_code == 0
    assert "Hello, {name}" in (workspace / "hello.py").read_text(encoding="utf-8")


def test_three_repair_attempts_receive_diagnostics(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "hello.py").write_text("def greeting():\n    return 'old'\n", encoding="utf-8")
    (workspace / "test_greeting.py").write_text(
        "from hello import greeting\ndef test_greeting():\n    assert greeting() == 'fixed'\n", encoding="utf-8"
    )

    class ThreeRepairs:
        prompts = []

        def generate(self, request):
            self.prompts.append(request.prompt)
            value = "fixed" if len(self.prompts) == 4 else "wrong"
            return LLMResponse(
                text=json.dumps({"target": "hello.py", "proposed_content":
                                 f"def greeting():\n    return '{value}'\n"}),
                model="test-model", provider="test-provider", completed=True,
            )

    model = ThreeRepairs()
    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=model, model="test-model",
    )
    result = executor.execute("Update `hello.py` greeting", workspace,
                              personal_permission_granted=True, validation_tool="pytest")
    assert result.test_exit_code == 0
    assert len(model.prompts) == 4
    assert "exit_code" in model.prompts[1]
    assert "fixed" in (workspace / "hello.py").read_text(encoding="utf-8")


def test_node_validation_runs_test_and_build(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "main.js").write_text("module.exports = 'old';\n", encoding="utf-8")
    (workspace / "check.js").write_text(
        "if (require('./main') !== 'updated') process.exit(1);\n", encoding="utf-8"
    )
    (workspace / "package.json").write_text(json.dumps({
        "scripts": {"test": "node check.js", "build": "node check.js"}
    }), encoding="utf-8")

    class NodeProposal:
        def generate(self, request):
            return LLMResponse(
                text=json.dumps({"target": "main.js", "proposed_content":
                                 "module.exports = 'updated';\n"}),
                model="test-model", provider="test-provider", completed=True,
            )

    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=NodeProposal(), model="test-model",
    )
    result = executor.execute("Update `main.js`", workspace, personal_permission_granted=True)
    assert result.test_exit_code == 0
    assert "npm_test: passed" in result.validation
    assert "npm_build: passed" in result.validation


def test_typescript_and_rust_validation_plans(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "Cargo.toml").write_text("[package]\nname='sample'\nversion='0.1.0'\n", encoding="utf-8")
    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=LocalProposal(), model="test-model",
    )
    workspace = SafeWorkspace(tmp_path)
    assert [tool for tool, _, _ in executor._validation_plan(workspace, ("main.ts",), None)] == ["tsc_no_emit"]
    assert [tool for tool, _, _ in executor._validation_plan(workspace, ("tsconfig.json",), None)] == ["tsc_no_emit"]
    assert [tool for tool, _, _ in executor._validation_plan(workspace, ("src/main.rs",), None)] == ["cargo_test", "cargo_check"]
    assert [tool for tool, _, _ in executor._validation_plan(workspace, ("Cargo.toml",), None)] == ["cargo_test", "cargo_check"]


def test_three_failed_repairs_restore_original_file(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    original = "def greeting():\n    return 'original'\n"
    (workspace / "hello.py").write_text(original, encoding="utf-8")
    (workspace / "test_greeting.py").write_text(
        "from hello import greeting\ndef test_greeting():\n    assert greeting() == 'fixed'\n", encoding="utf-8"
    )

    class BrokenProposal:
        calls = 0

        def generate(self, request):
            self.calls += 1
            return LLMResponse(
                text=json.dumps({"target": "hello.py", "proposed_content":
                                 "def greeting():\n    return 'wrong'\n"}),
                model="test-model", provider="test-provider", completed=True,
            )

    model = BrokenProposal()
    executor = PersonalCodingExecutor(
        dispatcher=EventDispatcher(), permission_gate=PermissionGate(),
        journal_root=tmp_path / "journal", llm=model, model="test-model",
    )
    with pytest.raises(ValidationError):
        executor.execute("Update `hello.py` greeting", workspace,
                         personal_permission_granted=True, validation_tool="pytest")
    assert model.calls == 4
    assert (workspace / "hello.py").read_text(encoding="utf-8") == original
