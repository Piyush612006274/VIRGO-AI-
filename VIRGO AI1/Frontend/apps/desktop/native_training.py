"""Native workspace commands, correction review and training progress."""
from __future__ import annotations

import json
import re
import sqlite3

from PySide6.QtCore import QSignalBlocker, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QGroupBox, QLabel, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QVBoxLayout,
)

from virgo.contracts.models import SessionMessageRole
from virgo.slm.feedback import approve_correction, approved_examples, remove_correction


def command(text: str) -> str | None:
    """Only standalone commands can start a job. Ignore incidental mentions."""
    if re.fullmatch(
        r"(?:virgo[, ]+)?(?:what(?:'s| is) your training status|training kahan tak hui|"
        r"training kaha tak hui hai|training kahan tak hui hai|(?:your |my |slm )?training "
        r"(?:progress|status)|tumhari training|aapki training)[ .?।]*",
        text.strip(), re.I,
    ):
        return "status"
    if len(text) > 100 or "\n" in text or "?" in text:
        return None
    text = " ".join(text.casefold().rstrip(" .!।").replace("-", " ").split())
    text = re.sub(r"^(?:(?:hey )?virgo[, ]+|please |विर्गो[, ]+)+", "", text)
    text = re.sub(r"^(?:apna |apne |apni )", "", text)
    text = re.sub(r"\b(?:एस एल एम|एसएलएम|s l m)\b", "slm", text)
    if mode := re.fullmatch(r"(?:/train auto|self train(?:ing)? mode) (on|off)(?: karo)?", text):
        return "auto_" + mode[1]
    if re.fullmatch(
        r"/train|(?:start )?(?:self train(?:ing)?|(?:train|retrain) (?:the )?(?:virgo )?(?:native |local )?slm|"
        r"(?:virgo )?slm (?:ko |ki )?(?:self )?train(?:ing)?|slm (?:की |को )?ट्रेन(?:िंग)?)"
        r"(?: start| shuru| शुरू)?(?: karo| kro| kar do| करो)?", text
    ):
        return "start"
    if text in {"/training", "open training", "training kholo", "slm training kholo"}:
        return "open"
    if text in {"galat jawab", "wrong answer", "last answer was wrong", "galat jawab diya", "गलत जवाब"}:
        return "correct"
    if text in {"/rollback", "rollback slm", "roll back slm", "slm rollback karo"}:
        return "rollback"
    match = re.fullmatch(
        r"(?:(?:/train(?:ing)?|(?:slm )?training|slm) (?:ka )?(status|pause|resume|cancel|stop)"
        r"(?: karo| batao| dikhao)?|(pause|resume|cancel|stop) (?:slm )?training)", text
    )
    if match:
        return match[1] or match[2]
    return None


def _label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _scores(report: dict) -> str:
    if "definition_matches" not in report or "general_matches" not in report:
        return ""
    return (f"Decoder only · Definitions {report['definition_matches']}/270 exact · "
            f"General {report.get('general_content_matches', report['general_matches'])}/39 content checks "
            f"({report['general_matches']} exact) · "
            f"Corrections {report.get('corrections_verified', 0)}/{report.get('correction_count', 0)}")


class NativeTrainingPanel(QGroupBox):
    progress = Signal(str)

    def __init__(self, controller):
        super().__init__("Virgo Native")
        self.controller = controller
        self.view = view = controller.screens.learning
        self.directory = controller._app_settings.data_directory
        self.root = controller._native.root
        self._notify_session = None
        self._notify_chat = False
        self._displayed_version = None
        view.native_training = self
        view.training_heading.setText("Self-training")
        # The legacy adapter queue and its collection preference remain untouched.
        for control in (
            view.conversation_auto_training, view.import_legacy_candidates,
            view.conversation_candidates, view.conversation_candidate_detail,
            view.conversation_training_split, view.approve_conversation_candidate,
            view.reject_conversation_candidate, view.delete_conversation_candidate,
            view.conversation_training_note,
        ):
            control.hide()
        for name in ("candidates_heading", "training_history_heading"):
            if hasattr(view, name):
                getattr(view, name).hide()
        view.conversation_learning_consent.setText("Train after I approve a correction this session")
        view.conversation_learning_consent.setToolTip(
            "Only the question and reply you approve join future training runs."
        )
        index = view.content_layout.indexOf(view.conversation_learning_consent)
        view.content_layout.insertWidget(index + 1, self)
        layout = QVBoxLayout(self)
        self.summary = _label()
        layout.addWidget(self.summary)
        view.training_status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(view.training_status)
        self.bar = QProgressBar()
        self.bar.setAccessibleName("Native training progress")
        self.bar.setRange(0, 100)
        self.bar.hide()
        layout.addWidget(self.bar)
        actions = QGridLayout()
        view.train_conversation_slm.setText("Train SLM")
        view.train_conversation_slm.setObjectName("primary")
        self.cancel = QPushButton("Cancel run")
        self.cancel.clicked.connect(self.cancel_run)
        self.cancel.setEnabled(False)
        view.rollback_conversation_adapter.setText("Roll back")
        view.rollback_conversation_adapter.setEnabled(False)
        actions.addWidget(view.train_conversation_slm, 0, 0)
        actions.addWidget(self.cancel, 0, 1)
        actions.addWidget(view.rollback_conversation_adapter, 0, 2)
        layout.addLayout(actions)
        view.conversation_training_paused.setText("Pause training")
        layout.addWidget(view.conversation_training_paused)
        commands = _label("Chat commands   /train  ·  /train status  ·  /train auto on  ·  /correct  ·  /teach  ·  /build")
        commands.setObjectName("muted")
        layout.addWidget(commands)
        self.editor = QGroupBox("Review a correction")
        edit = QVBoxLayout(self.editor)
        row = QGridLayout()
        self.last = QPushButton("Use last reply")
        self.last.clicked.connect(lambda: self.last_reply())
        self.saved = QComboBox()
        self.saved.setAccessibleName("Approved corrections")
        self.saved.setMinimumContentsLength(10)
        self.saved.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.saved.currentIndexChanged.connect(self.select)
        row.addWidget(self.saved, 0, 0)
        row.addWidget(self.last, 0, 1)
        row.setColumnStretch(0, 1)
        edit.addLayout(row)
        self.prompt = self._field("Enter a question", 54)
        self.incorrect = self._field("Previous reply", 54)
        self.incorrect.setReadOnly(True)
        self.incorrect.hide()
        self.corrected = self._field("Write the answer Virgo should give", 70)
        self.previous_label = _label("Previous reply · excluded from training")
        self.previous_label.hide()
        edit.addWidget(_label("Question"))
        edit.addWidget(self.prompt)
        edit.addWidget(self.previous_label)
        edit.addWidget(self.incorrect)
        edit.addWidget(_label("Correct reply"))
        edit.addWidget(self.corrected)
        self.note = _label("Approve a question and reply to train on them locally. Keep private details out.")
        edit.addWidget(self.note)
        buttons = QGridLayout()
        self.approve = QPushButton("Approve correction")
        self.approve.clicked.connect(self.save)
        self.remove = QPushButton("Remove")
        self.remove.setEnabled(False)
        self.remove.clicked.connect(self.forget)
        buttons.addWidget(self.approve, 0, 0)
        buttons.addWidget(self.remove, 0, 1)
        edit.addLayout(buttons)
        layout.addWidget(self.editor)
        layout.addWidget(_label("Training history"))
        layout.addWidget(view.conversation_training_history)
        self.build = QPushButton("Review a code change")
        self.build.clicked.connect(lambda: self.open_build())
        layout.addWidget(self.build)
        self.progress.connect(self._progress)

    @staticmethod
    def _field(name, height):
        field = QPlainTextEdit()
        field.setAccessibleName(name)
        field.setPlaceholderText(name)
        field.setFixedHeight(height)
        return field

    def _current_id(self):
        try:
            return (self.root / "active.txt").read_text(encoding="ascii").strip()
        except (OSError, ValueError):
            return ""

    def showEvent(self, event):
        super().showEvent(event)
        if self._current_id() != self._displayed_version:
            self.refresh()

    def refresh(self):
        view = self.view
        try:
            pairs = approved_examples(self.directory)
        except (OSError, sqlite3.Error):
            self.note.setText("Could not read the correction list. Check the local learning folder.")
            return
        with QSignalBlocker(self.saved):
            self.saved.clear()
            self.saved.addItem(f"New example · {len(pairs)} approved")
            for _, q, a in pairs:
                self.saved.addItem(q[:60], (q, a))
        self.remove.setEnabled(False)
        active = self._displayed_version = self._current_id()
        view.conversation_training_history.clear()
        self.summary.setText("No verified checkpoint loaded.")
        previous = (self.root / "previous.txt").is_file()
        for path in sorted(self.root.glob("versions/*/report.json"), reverse=True):
            try:
                report = json.loads(path.read_text(encoding="utf8"))
                if not isinstance(report, dict) or report.get("version_id") != path.parent.name:
                    continue
                selected = active == path.parent.name and report.get("passed") is True
                state = "Active" if selected else "Passed" if report.get("passed") else "Rejected"
                if selected:
                    self.summary.setText(
                        f"{report['training_examples']:,} examples · {len(pairs)} corrections approved\n"
                        + (_scores(report) or "Checkpoint " + active)
                    )
                view.conversation_training_history.addItem(
                    f"{state} · {path.parent.name} · {report.get('training_examples', 0)} examples"
                )
            except (KeyError, OSError, ValueError, TypeError):
                continue
        view.rollback_conversation_adapter.setEnabled(previous and not self.controller._training_active)
        if not self.controller._training_active:
            view.training_status.setText(
                "Ready to train locally." if self.controller._native.health_check()
                else "Choose Train SLM to build a verified checkpoint."
            )

    def select(self, index):
        pair = self.saved.itemData(index)
        self._draft(*(pair or ("", "")))
        with QSignalBlocker(self.saved):
            self.saved.setCurrentIndex(index)
        self.remove.setEnabled(bool(pair))

    def _draft(self, question="", answer="", old=""):
        with QSignalBlocker(self.saved):
            self.saved.setCurrentIndex(0)
        self.remove.setEnabled(False)
        self.prompt.setPlainText(question)
        self.corrected.setPlainText(answer)
        self.incorrect.setPlainText(old)
        self.incorrect.setVisible(bool(old))
        self.previous_label.setVisible(bool(old))

    def last_reply(self, answer=""):
        controller = self.controller
        session = controller._active_session_id
        history = list(controller.repository.load_history(session)) if session else []
        if len(history) < 2 or history[-2].role != SessionMessageRole.USER or history[-1].role != SessionMessageRole.ASSISTANT:
            self._draft(answer=answer)
            self.note.setText("No completed reply found in this chat. Enter the question and correct reply.")
            return
        self._draft(history[-2].text, answer, history[-1].text)
        self.note.setText("Review the question and replacement. The previous reply stays out of training.")
        self.corrected.setFocus()

    def save(self):
        if self.controller._training_active:
            return
        q, a = self.prompt.toPlainText(), self.corrected.toPlainText()
        if self.incorrect.toPlainText() and self.incorrect.toPlainText().strip() == a.strip():
            self.note.setText("Enter a corrected reply before approving.")
            return
        try:
            changed = approve_correction(self.directory, q, a)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        except (OSError, sqlite3.Error):
            self.note.setText("Could not save this correction.")
            return
        if not changed:
            self.note.setText("This pair is already approved.")
            return
        self._draft()
        self.refresh()
        self.note.setText("Approved locally. The next run will test this correction before activation.")
        if self.view.conversation_learning_consent.isChecked():
            self.train()

    def forget(self):
        pair = self.saved.currentData()
        if not pair or self.controller._training_active:
            return
        if QMessageBox.question(
            self, "Remove correction", "Exclude this pair from future training? Existing checkpoints retain their weights.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_correction(self.directory, pair[0])
        except (OSError, sqlite3.Error):
            self.note.setText("Could not remove the correction.")
            return
        self._draft()
        self.refresh()
        self.note.setText("Removed from future training. Existing checkpoints are unchanged.")

    def open_build(self, instruction=""):
        screens = self.controller.screens
        screens.select_screen("Learning")
        if instruction:
            self.view.self_build_target.clear()
            self.view.self_build_instruction.setText(instruction)
        self.view.self_build_auto_install.setChecked(False)
        self.view.self_build_instruction.setFocus()
        QTimer.singleShot(0, self, lambda: screens.learning_scroll.ensureWidgetVisible(self.view.self_build_instruction))

    def route(self, text):
        value = text.strip()
        action = command(value)
        payload = re.fullmatch(r"/(correct|teach|build)(?:\s+(.+))?", value, re.I | re.S)
        if payload:
            action = payload[1].lower()
        if not action:
            return False
        extra = (payload[2] or "").strip() if payload else ""
        controller = self.controller
        chat = controller.screens.conversation
        if action == "open":
            controller.screens.focus_local_training()
            return True
        if action in {"correct", "teach"}:
            if controller._training_active:
                chat.append_message("Virgo", "Wait for training to finish before adding a correction.")
                return True
            controller.screens.select_screen("Learning")
            if action == "correct":
                self.last_reply(extra)
            else:
                q, _, a = extra.partition("=>")
                self._draft(q.strip(), a.strip())
                self.note.setText("Review both fields, then approve to save this example locally.")
            QTimer.singleShot(0, self, lambda: controller.screens.learning_scroll.ensureWidgetVisible(self.editor))
            return True
        if action == "build":
            self.open_build(extra)
            return True
        chat.append_message("User", text)
        paused = self.view.conversation_training_paused
        if action == "start":
            self.train(notify=True)
        elif action in {"auto_on", "auto_off"}:
            enabled = action == "auto_on"
            self.view.conversation_learning_consent.setChecked(enabled)
            chat.append_message(
                "Virgo", "I’ll start training after you approve a correction in this session."
                if enabled else "Automatic retraining is off. Use /train to start manually."
            )
            return True
        elif action in {"cancel", "stop"}:
            self.cancel_run()
        elif action in {"pause", "resume"}:
            paused.setChecked(action == "pause")
        elif action == "rollback":
            self.rollback()
            return True
        status = self.view.training_status.text()
        if action == "status":
            if self._current_id() != self._displayed_version:
                self.refresh()
            status = self.summary.text() + "\n" + status
        chat.append_message("Virgo", status)
        return True

    def cancel_run(self):
        if not self.controller._training_active:
            self.view.training_status.setText("No training job is running.")
            return
        self.controller._conversation_training_cancel.set()
        self.cancel.setEnabled(False)
        self.view.training_status.setText("Cancellation requested. Waiting for the current batch.")

    @Slot(str)
    def _progress(self, text):
        if not self.controller._training_active or self.controller._conversation_training_cancel.is_set():
            return
        if self.controller._conversation_training_pause.is_set():
            return
        self.view.training_status.setText(text)
        match = re.search(r"Epoch (\d+)/(\d+)", text, re.I)
        if match and int(match[2]):
            self.bar.setValue(int(95 * int(match[1]) / int(match[2])))

    def train(self, *, notify=False):
        controller = self.controller
        view = self.view
        if controller._training_active:
            view.training_status.setText("Training is already running.")
            return
        if controller._conversation_training_pause.is_set():
            view.training_status.setText("Training is paused. Resume it before starting.")
            return
        controller._conversation_training_cancel.clear()
        controller._training_active = True
        self._notify_chat = notify
        self._notify_session = controller._active_session_id
        view.train_conversation_slm.setEnabled(False)
        view.rollback_conversation_adapter.setEnabled(False)
        self.cancel.setEnabled(True)
        self.editor.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        view.training_status.setText("Starting Virgo Native training locally. Use /train status for progress.")

        def run():
            from virgo.slm.workspace_train import train
            try:
                return train(self.directory, pause=controller._conversation_training_pause,
                             cancel=controller._conversation_training_cancel, progress=self.progress.emit)
            except InterruptedError:
                return {"cancelled": True}
            except RuntimeError as error:
                if str(error).startswith(("Another Virgo training", "Training stopped.")):
                    return {"error": str(error)}
                return {"error": "Check the local training setup and available memory."}
            except (OSError, sqlite3.Error, ValueError):
                return {"error": "Check the training dataset and local file permissions."}

        controller._run(run, self._complete, on_error=lambda msg: self._complete({"error": msg}))

    @Slot(object)
    def _complete(self, report):
        controller = self.controller
        controller._training_active = False
        if controller._closed:
            return
        self.cancel.setEnabled(False)
        self.view.train_conversation_slm.setEnabled(True)
        self.editor.setEnabled(True)
        self.refresh()
        self.bar.hide()
        if report.get("cancelled"):
            status = "Training cancelled. The active checkpoint was preserved."
        elif report.get("error"):
            status = "Training failed. " + report["error"]
        elif report.get("activated"):
            status = "Verified and activated. The next reply will use the new weights."
            if not controller._configured_models:
                controller._prefer_local_on_start = True
                controller._run(controller._load_readiness, controller._apply_readiness)
        else:
            status = "Candidate rejected. The active checkpoint was preserved."
            reasons = report.get("regressions") or ()
            if reasons:
                status += " " + " ".join(map(str, reasons))[:400]
        if scores := _scores(report):
            status += "\n" + scores
        self.view.training_status.setText(status)
        if self._notify_chat and self._notify_session == controller._active_session_id:
            controller.screens.conversation.append_message("Virgo", status)

    def rollback(self):
        from virgo.slm.native import rollback
        if self.controller._training_active:
            self.view.training_status.setText("Finish or cancel training before switching versions.")
            return
        if QMessageBox.question(
            self, "Roll back Virgo Native", "Use the previous verified checkpoint for new replies?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            version = rollback(self.root)
        except (OSError, ValueError, RuntimeError):
            message = "Unable to restore a verified previous checkpoint."
        else:
            message = f"Restored Virgo Native checkpoint {version}."
        self.refresh()
        self.view.training_status.setText(message)
        self.controller.screens.conversation.append_message("Virgo", message)
