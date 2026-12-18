"""Native workspace checks use temporary storage and no device or real training."""
from functools import partial
from time import monotonic, sleep
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QMessageBox

from apps.desktop.controller import DesktopApplicationController
from apps.desktop.native_training import command
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.contracts.models import SessionMessage, SessionMessageRole
from virgo.infrastructure.config import AppSettings
from virgo.slm import native, workspace_train
from virgo.slm.conversation_dataset import load_preferences
from virgo.slm.feedback import approve_correction, approved_examples, remove_correction


def test_corrections_are_private_approved_and_replaceable(tmp_path):
    assert not approved_examples(tmp_path)
    assert not (tmp_path / "learning").exists()
    assert approve_correction(tmp_path, "Which colour is indigo?", "A deep shade of blue.")
    assert not approve_correction(tmp_path, "Which colour is indigo?", "A deep shade of blue.")
    assert approve_correction(tmp_path, "Which colour is indigo?", "A shade between blue and violet.")
    assert approved_examples(tmp_path) == [("correction", "Which colour is indigo?", "A shade between blue and violet.")]
    assert remove_correction(tmp_path, "which colour is indigo")
    assert not approved_examples(tmp_path)


def test_secret_and_validation_examples_are_rejected(tmp_path):
    from virgo.slm.companion import HELD_OUT
    from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES
    from virgo.slm.concepts import CONCEPTS
    for prompt, reply in (
        ("Test", "Use private@example.org"), ("What is my pin?", "PIN 1234"),
        (HELD_OUT[0][1], "Some text"), (FIXED_EVALUATION_CASES[0]["prompt"], "Wrong"),
        (f"What is {CONCEPTS[0][0]}?", "No training on a validation case"),
        ("question", "too long " * 100),
    ):
        with pytest.raises(ValueError):
            approve_correction(tmp_path, prompt, reply)
    assert not approved_examples(tmp_path)


def test_standalone_commands_only():
    for text in ("/train", "Virgo apna SLM train karo", "slm ki training start karo",
                 "Please train Virgo SLM", "Self-train", "एसएलएम ट्रेन करो"):
        assert command(text) == "start", text
    assert command("/train cancel") == "cancel"
    assert command("slm training ka status batao") == "status"
    assert command("What is your training status?") == "status"
    assert command("Training progress.") == "status"
    assert command("Virgo, training kahan tak hui?") == "status"
    assert command("What level?") is None
    assert command("resume training") == "resume"
    for text in ("Explain how to train SLM", "train slm?", "Never train SLM", "/train\nrandom prompt"):
        assert command(text) is None


@pytest.fixture
def workspace(tmp_path, app, monkeypatch):
    monkeypatch.delenv("VIRGO_LLM_MODE", raising=False)
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    controller = window.controller
    controller.repository.initialize()
    controller._ensure_active_session()
    controller._refresh_conversation_learning()
    window.resize(800, 540)
    window.show()
    try:
        yield controller
    finally:
        controller._conversation_training_cancel.set()
        window.close()
        window.deleteLater()
        app.processEvents()


def wait_until(app, condition):
    deadline = monotonic() + 4
    while not condition() and monotonic() < deadline:
        app.processEvents()
        sleep(.01)
    assert condition()


def send(controller, text):
    controller.screens.conversation.text_input.setText(text)
    controller.send_text()
    assert not controller.screens.conversation.text_input.text()


def test_review_last_answer_and_manual_teaching(workspace, tmp_path, monkeypatch, app):
    panel = workspace._native_panel
    run = Mock()
    monkeypatch.setattr(panel, "train", run)
    for role, text in [(SessionMessageRole.USER, "What sound does a cow make?"),
                       (SessionMessageRole.ASSISTANT, "Meow")]:
        workspace.repository.append_message(SessionMessage.create(
            session_id=workspace._active_session_id, role=role, text=text,
        ))
    send(workspace, "/correct A cow says moo.")
    app.processEvents()
    assert panel.prompt.toPlainText() == "What sound does a cow make?"
    assert panel.incorrect.toPlainText() == "Meow"
    assert panel.corrected.toPlainText() == "A cow says moo."
    assert not approved_examples(tmp_path)
    panel.approve.click()
    assert approved_examples(tmp_path) == [("correction", "What sound does a cow make?", "A cow says moo.")]
    run.assert_not_called()
    panel.view.conversation_learning_consent.setChecked(True)
    send(workspace, "/teach How do you spell wind? => W, I, N, D.")
    assert len(approved_examples(tmp_path)) == 1
    panel.approve.click()
    run.assert_called_once_with()
    assert len(approved_examples(tmp_path)) == 2
    assert not load_preferences(tmp_path)["collection_consent"]
    panel.saved.setCurrentIndex(1)
    assert panel.saved.currentData()[0] == panel.prompt.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    panel.remove.click()
    assert len(approved_examples(tmp_path)) == 1


def test_training_progress_cancel_resume_and_rollback(workspace, monkeypatch, app):
    calls = []

    def train(directory, *, cancel, pause, progress):
        calls.append(directory)
        progress("Epoch 1/10")
        if cancel.wait(timeout=5):
            raise InterruptedError
        raise RuntimeError("expected cancellation")

    monkeypatch.setattr(workspace_train, "train", train)
    panel = workspace._native_panel
    send(workspace, "Virgo SLM train karo")
    wait_until(app, lambda: panel.bar.value() > 0)
    assert not panel.editor.isEnabled()
    assert workspace._training_active
    send(workspace, "/train")
    assert len(calls) == 1
    send(workspace, "/train pause")
    assert workspace._conversation_training_pause.is_set()
    send(workspace, "/train resume")
    assert not workspace._conversation_training_pause.is_set()
    send(workspace, "/train cancel")
    wait_until(app, lambda: not workspace._training_active)
    assert panel.editor.isEnabled()
    assert "cancelled" in panel.view.training_status.text()
    rollback = Mock(return_value="previous")
    monkeypatch.setattr(native, "rollback", rollback)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    send(workspace, "/rollback")
    rollback.assert_called_once_with(workspace._native.root)
    assert "previous" in panel.view.training_status.text()


def test_training_reports_rejection_and_does_not_install_code(workspace, monkeypatch, app):
    monkeypatch.setattr(workspace_train, "train", lambda *_args, **_kwargs: {
        "activated": False, "regressions": ["Regression detected"],
        "definition_matches": 211, "general_matches": 17,
    })
    view = workspace.screens.learning
    view.train_conversation_slm.click()
    wait_until(app, lambda: not workspace._training_active)
    assert "rejected" in view.training_status.text()
    assert "211/270" in view.training_status.text()
    assert "17/39" in view.training_status.text()
    view.self_build_auto_install.setChecked(True)
    send(workspace, "/build Improve font sizes in settings")
    assert not view.self_build_auto_install.isChecked()
    assert view.self_build_instruction.text() == "Improve font sizes in settings"
    assert workspace._self_build is None
