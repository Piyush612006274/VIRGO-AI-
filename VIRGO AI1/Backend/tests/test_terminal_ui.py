from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QMessageBox

from apps.desktop.controller import DesktopApplicationController
from virgo.capabilities.tools import terminal


def test_local_ui_approval_starts_elevated_job(monkeypatch):
    monkeypatch.setattr(terminal, "pending_elevations",
                        lambda: [{"job_id": "original", "package_id": "Example.Tool"}])
    approval = Mock(return_value={"running": True, "job_id": "elevated"})
    monkeypatch.setattr(terminal, "approve_elevation", approval)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    conversation = Mock()
    fake = SimpleNamespace(screens=SimpleNamespace(conversation=conversation))
    DesktopApplicationController._check_terminal_elevation(fake)
    approval.assert_called_once_with("original")
    assert "elevated" in conversation.append_message.call_args.args[1]
