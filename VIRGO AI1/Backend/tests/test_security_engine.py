import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

from virgo.capabilities.security.checks import DependencyManifestCheck
from virgo.capabilities.security.intelligence import AuthorizedAssessmentWorkflow
from virgo.contracts.models.security import (
    DefensiveObjective,
    SecurityAnalysisRequest,
    SecurityOperation,
    SecurityScope,
    SecurityTarget,
    SecurityTargetType,
)


def test_dependency_audit_uses_installed_scanner_and_structured_arguments(tmp_path, monkeypatch):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("sample==1.0", encoding="utf-8")
    monkeypatch.setattr("virgo.capabilities.security.checks.shutil.which", lambda name: "pip-audit")
    runner = Mock(return_value=Mock(
        stdout=json.dumps({"dependencies": [{"name": "sample", "vulns": [{"id": "PYSEC-1"}]}]}),
        returncode=1,
    ))
    monkeypatch.setattr(subprocess, "run", runner)
    findings = DependencyManifestCheck().execute(manifest, "requirements.txt", "sample==1.0")
    runner.assert_called_once()
    assert runner.call_args.args[0][:3] == ["pip-audit", "--format", "json"]
    assert runner.call_args.kwargs["shell"] is False
    assert any("PYSEC-1" in item.title for item in findings)


def test_dependency_audit_degrades_without_optional_scanner(tmp_path, monkeypatch):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("sample==1.0", encoding="utf-8")
    monkeypatch.setattr("virgo.capabilities.security.checks.shutil.which", lambda _: None)
    assert DependencyManifestCheck().execute(manifest, "requirements.txt", "sample==1.0") == ()


def test_assessment_workflow_rejects_network_scope_without_active_permission(tmp_path):
    class Analyzer:
        def analyze(self, *_args):
            raise AssertionError("out-of-policy request reached the analyzer")

    scope = SecurityScope(
        target=SecurityTarget(target_type=SecurityTargetType.LOCAL_ENDPOINT, root=str(tmp_path)),
        ownership_confirmed=True,
        allow_network=True,
        network_targets=("127.0.0.1",),
        network_ports=(8080,),
    )
    request = SecurityAnalysisRequest(scope=scope, objective=DefensiveObjective.NETWORK_VISIBILITY)
    try:
        AuthorizedAssessmentWorkflow(Analyzer()).assess(request)
    except Exception as error:
        assert "dedicated permission workflow" in str(error)
    else:
        raise AssertionError("network assessment bypassed its dedicated permission workflow")
