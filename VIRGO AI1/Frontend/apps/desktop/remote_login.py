"""Supabase email-OTP login with visible, optional activity-sharing consent."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)


class _Signals(QObject):
    finished = Signal(bool, str)


class _LoginWorker(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = _Signals()

    def run(self):
        try:
            self.operation()
            self.signals.finished.emit(True, "")
        except Exception as error:
            message = str(error)
            if len(message) > 240:
                message = message[:240]
            self.signals.finished.emit(False, message)


class RemoteLoginDialog(QDialog):
    def __init__(self, activity_client, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Virgo email sign-in")
        self.client = activity_client
        self._worker = None
        self._share_after_verify = False
        self.email = QLineEdit()
        self.email.setPlaceholderText("Your email address")
        old_session = activity_client.session()
        self.email.setText(str(old_session.get("email", "")))
        self.code = QLineEdit()
        self.code.setPlaceholderText("6-digit email code")
        self.code.setMaxLength(8)
        self.code.setEchoMode(QLineEdit.EchoMode.Password)
        self.share_activity = QCheckBox(
            "Share my chat and task messages with the Virgo workspace owner"
        )
        self.share_activity.setChecked(False)
        self.share_activity.setToolTip(
            "Only completed message pairs are shared. You can turn this off later in Settings."
        )
        self.status = QLabel(
            "Sign in by email. Activity sharing is optional and off until you choose it."
        )
        self.status.setWordWrap(True)
        self.send = QPushButton("Send one-time code")
        self.verify = QPushButton("Verify and open Virgo")
        form = QFormLayout()
        form.addRow("Email", self.email)
        form.addRow("Code", self.code)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addLayout(form)
        layout.addWidget(self.share_activity)
        layout.addWidget(self.send)
        layout.addWidget(self.verify)
        self.send.clicked.connect(self.request_code)
        self.verify.clicked.connect(self.verify_code)

    def _run(self, operation, status):
        if self._worker is not None:
            return
        self.send.setEnabled(False)
        self.verify.setEnabled(False)
        self.status.setText(status)
        self._worker = _LoginWorker(operation)
        self._worker.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(self._worker)

    def request_code(self):
        email = self.email.text().strip()
        self._run(lambda: self.client.request_otp(email), "Sending one-time code…")

    def verify_code(self):
        email = self.email.text().strip()
        code = self.code.text().strip()
        self._share_after_verify = self.share_activity.isChecked()
        self._run(
            lambda: self.client.verify_otp(
                email, code, share_activity=self._share_after_verify
            ),
            "Verifying email and signing in…",
        )

    def _finished(self, success: bool, message: str):
        self._worker = None
        self.send.setEnabled(True)
        self.verify.setEnabled(True)
        if success and self.status.text().startswith("Verifying email"):
            self.code.clear()
            self.accept()
        elif success:
            self.status.setText("Code sent. Check your email and enter the code above.")
        else:
            self.status.setText(message or "Sign-in failed. Check the service and try again.")

    def reject(self):
        if self._worker is None:
            super().reject()
