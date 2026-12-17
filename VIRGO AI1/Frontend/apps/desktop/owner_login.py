"""Email-code sign-in dialog for the local workspace."""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout
from virgo.capabilities.authentication.owner import OwnerVerification, smtp_configured


class _Signals(QObject):
    done = Signal(str)


class _Send(QRunnable):
    def __init__(self, auth, email):
        super().__init__()
        self.auth, self.email, self.signals = auth, email, _Signals()

    def run(self):
        try:
            self.auth.request_code(self.email)
            self.signals.done.emit('')
        except ValueError as error:
            self.signals.done.emit(str(error))
        except Exception:
            self.signals.done.emit('Could not send email. Check SMTP configuration and connection.')


class OwnerLoginDialog(QDialog):
    def __init__(self, data_directory, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Virgo email verification')
        self.auth = OwnerVerification(data_directory)
        self._worker = None
        self.email = QLineEdit()
        self.email.setPlaceholderText('Your email address')
        owner = self.auth.owner()
        if owner:
            self.email.setText(owner)
            self.email.setReadOnly(True)
        self.code = QLineEdit()
        self.code.setPlaceholderText('8-digit email code')
        self.code.setMaxLength(8)
        self.code.setEchoMode(QLineEdit.EchoMode.Password)
        self.send = QPushButton('Send code')
        self.verify = QPushButton('Verify and continue')
        self.status = QLabel('Verify your email to open this workspace.' if smtp_configured() else 'Login is unavailable: email service is not configured. Contact the Virgo administrator.')
        self.status.setWordWrap(True)
        form = QFormLayout()
        form.addRow('Email', self.email)
        form.addRow('Code', self.code)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addLayout(form)
        layout.addWidget(self.send)
        layout.addWidget(self.verify)
        self.send.clicked.connect(self.request_code)
        self.verify.clicked.connect(self.verify_code)

    def request_code(self):
        if self._worker is not None:
            return
        self.send.setEnabled(False)
        self.verify.setEnabled(False)
        self.status.setText('Sending verification code…')
        self._worker = _Send(self.auth, self.email.text())
        self._worker.signals.done.connect(self._sent)
        QThreadPool.globalInstance().start(self._worker)

    def _sent(self, error):
        self._worker = None
        self.send.setEnabled(True)
        self.verify.setEnabled(True)
        self.status.setText(error or 'Code sent. Check your email; it expires in five minutes.')

    def verify_code(self):
        try:
            if self.auth.verify(self.code.text()):
                self.code.clear()
                self.accept()
                return
            self.status.setText('Invalid, expired or already used code. Try again or request a new code.')
        except (OSError, ValueError):
            self.status.setText('Could not save or read the workspace owner.')

    def reject(self):
        if self._worker is None:
            super().reject()
